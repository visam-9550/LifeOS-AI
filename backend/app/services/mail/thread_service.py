"""Thread summarisation.

The summary is built from the messages actually retrieved from the provider. The model writes the prose; every decision, question,
commitment, deadline and pending reply must QUOTE the email it came from (checked against the real text) or it is dropped, and the
participants list is computed from headers, not by the model. Summaries are cached per thread VERSION, so a new message in the thread
automatically makes the cached summary stale.
"""
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.tracing import private_trace
from app.learning.safety import normalize, quote_is_real
from app.mail.providers.base import AccountRef, Message, Thread
from app.mail.safety import email_block
from app.prompts.mail import SUMMARY_SYSTEM, SUMMARY_USER
from app.repositories.owned import OwnedRepository
from app.schemas import mail_analysis as a
from app.services.llm_service import LLMProvider
from app.services.mail.audit_log import MailAudit
from app.services.mail.search_service import SearchService
from app.utils.time import utcnow

PROMPT_VERSION = "v1"
TOTAL_CHARS = 30000  # all message bodies together: the model is never handed an unbounded thread


def thread_text(thread: Thread) -> str:
    return "\n".join(f"{m.subject}\n{m.body_text}" for m in thread.messages)


def participants(thread: Thread, me: str) -> list[dict[str, Any]]:
    people: dict[str, dict[str, Any]] = {}
    for m in thread.messages:
        for person, sent in [(m.sender, 1), *[(p, 0) for p in (*m.to, *m.cc)]]:
            if person is None:
                continue
            row = people.setdefault(person.email, {"email": person.email, "name": person.name, "messages_sent": 0, "is_you": person.email == me.lower()})
            row["messages_sent"] += sent
            row["name"] = row["name"] or person.name
    return sorted(people.values(), key=lambda p: (-p["messages_sent"], p["email"]))


def locate(quote: str, claimed: str, thread: Thread) -> str | None:
    """The id of the message that REALLY contains `quote` (the claimed one if it does), else None."""
    by_id = {m.id: m for m in thread.messages}
    if claimed in by_id and quote_is_real(quote, f"{by_id[claimed].subject}\n{by_id[claimed].body_text}"):
        return claimed
    for m in thread.messages:
        if quote_is_real(quote, f"{m.subject}\n{m.body_text}"):
            return m.id
    return None


def validate_summary(draft: a.ThreadSummaryDraft, thread: Thread, me: str) -> tuple[dict[str, Any], int]:
    dropped = 0

    def evidence(items, extra=()) -> list[dict[str, Any]]:
        nonlocal dropped
        out = []
        for it in items:
            mid = locate(it.quote, it.message_id, thread) if it.text and it.quote else None
            if mid is None:
                dropped += 1  # no real quote behind it: not shown
                continue
            row = {"text": it.text, "quote": it.quote, "message_id": mid}
            row.update({k: getattr(it, k) or None for k in extra})
            out.append(row)
        return out[:15]

    by_id = {m.id: m for m in thread.messages}
    important = [{"message_id": i.message_id, "reason": i.reason, "subject": by_id[i.message_id].subject,
                  "date": by_id[i.message_id].date.isoformat() if by_id[i.message_id].date else None}
                 for i in draft.important_messages if i.message_id in by_id and i.reason][:8]
    data = {"topic": draft.topic, "summary": draft.summary, "participants": participants(thread, me), "important_messages": important,
            "decisions": evidence(draft.decisions), "questions": evidence(draft.questions), "commitments": evidence(draft.commitments, ("who", "deadline_text")),
            "deadlines": evidence(draft.deadlines), "pending_responses": evidence(draft.pending_responses), "next_actions": draft.next_actions[:10],
            "relevant_dates": draft.relevant_dates[:10]}
    return data, dropped


class ThreadService:
    def __init__(self, settings: Settings, search: SearchService, summaries: OwnedRepository, audit: MailAudit, llm: LLMProvider) -> None:
        self._s = settings
        self._search = search
        self._summaries = summaries
        self._audit = audit
        self._llm = llm

    async def summarize(self, user_id: ObjectId, thread_id: str, account_hint: str | None = None, *, refresh: bool = False) -> a.SummaryOut:
        account, thread = await self._search.get_thread(user_id, thread_id, account_hint)
        last = thread.messages[-1]
        version = f"{last.id}:{len(thread.messages)}:{PROMPT_VERSION}"
        key = {"connection_id": ObjectId(account.connection_id), "thread_id": thread_id, "kind": "summary", "version": version}
        if not refresh and (cached := await self._summaries.find_one(user_id, key)):
            return self._view(cached["data"], account, thread, cached["created_at"], cached=True)
        per_message = max(800, min(self._s.email_body_max_chars, TOTAL_CHARS // max(1, len(thread.messages))))
        emails = "\n\n".join(email_block(m, i, per_message) for i, m in enumerate(thread.messages, start=1))
        prompt = SUMMARY_USER.format(owner=account.email, count=len(thread.messages), truncated=" (older messages are not shown)" if thread.truncated else "", emails=emails)
        async with self._audit.track(user_id, "summarize", account, thread_id=thread_id):
            with private_trace():  # mail text must not reach a tracing service
                draft = await self._llm.structured(a.ThreadSummaryDraft, [SystemMessage(content=SUMMARY_SYSTEM), HumanMessage(content=prompt)])
        data, dropped = validate_summary(draft, thread, account.email)
        data["dropped_unsupported"] = dropped
        stored = await self._summaries.insert(user_id, {**key, "data": data})
        if stored is None:  # two requests summarised at once: both see the stored one
            stored = await self._summaries.find_one(user_id, key) or {"data": data, "created_at": utcnow()}
        return self._view(stored["data"], account, thread, stored["created_at"], cached=False)

    @staticmethod
    def _view(data: dict[str, Any], account: AccountRef, thread: Thread, created, *, cached: bool) -> a.SummaryOut:
        def ev(rows):
            return [a.EvidenceOut(**r) for r in rows]
        dates = [m.date for m in thread.messages if m.date]
        return a.SummaryOut(
            thread_id=thread.id, account=account.email, topic=data["topic"], summary=data["summary"], participants=[a.ParticipantOut(**p) for p in data["participants"]],
            message_count=len(thread.messages), first_date=min(dates) if dates else None, last_date=max(dates) if dates else None,
            important_messages=data["important_messages"], decisions=ev(data["decisions"]), questions=ev(data["questions"]), commitments=ev(data["commitments"]),
            deadlines=ev(data["deadlines"]), pending_responses=ev(data["pending_responses"]), next_actions=data["next_actions"], relevant_dates=data["relevant_dates"],
            source={"provider": "gmail", "account": account.email, "thread_id": thread.id, "message_ids": [m.id for m in thread.messages]},
            dropped_unsupported=data.get("dropped_unsupported", 0), truncated=thread.truncated, cached=cached, generated_at=created)

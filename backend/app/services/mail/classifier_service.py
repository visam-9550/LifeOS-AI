"""Email classification: category, priority, action-required, deadline, attachment and risk indicators.

Labels only. There is no code path from a classification to the mailbox: the provider contract has no archive, delete or label method,
and the OAuth scopes requested could not do it anyway. Categories are configurable; unknown labels from the model become "other".
Deadlines must be quoted from the email. Risk indicators are computed from headers and text by fixed rules, not by the model.
"""
import asyncio
from datetime import timedelta
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import ToolValidationError
from app.core.tracing import private_trace
from app.learning.safety import quote_is_real
from app.mail import safety
from app.mail.providers.base import AccountRef, Message, SearchQuery
from app.mail.safety import email_block
from app.prompts.mail import CLASSIFY_SYSTEM, CLASSIFY_USER
from app.repositories.owned import OwnedRepository
from app.schemas import mail_analysis as a
from app.services.llm_service import LLMProvider
from app.services.mail.audit_log import MailAudit
from app.services.mail.search_service import SearchService, check_id
from app.utils.time import utcnow

PRIORITIES = ("high", "medium", "low")
CAPPED = {"promotions", "notifications"}  # these can never be "high": marketing is not urgent however it is worded
PROMPT_VERSION = "v1"
EXCERPT = 1500
FETCH_CONCURRENCY = 6


def validate_item(item: a.ClassificationItemDraft, msg: Message, categories: list[str]) -> dict[str, Any]:
    category = item.category if item.category in categories else "other"
    priority = item.priority if item.priority in PRIORITIES else "medium"
    if category in CAPPED and priority == "high":
        priority = "medium"
    text = f"{msg.subject}\n{msg.body_text}"
    deadline = item.deadline_text if item.deadline_text and quote_is_real(item.deadline_text, text) else None  # a deadline must appear in the email
    return {"category": category, "priority": priority, "action_required": item.action_required, "reason": item.reason, "deadline_text": deadline}


class ClassifierService:
    def __init__(self, settings: Settings, search: SearchService, cache: OwnedRepository, audit: MailAudit, llm: LLMProvider) -> None:
        self._s = settings
        self._search = search
        self._cache = cache
        self._audit = audit
        self._llm = llm

    def categories(self) -> list[str]:
        return [c.strip().lower() for c in self._s.email_categories.split(",") if c.strip()]

    def _view(self, msg: Message, data: dict[str, Any], *, cached: bool) -> a.ClassifiedOut:
        signals = safety.suspicion_signals(msg)
        return a.ClassifiedOut(message_id=msg.id, thread_id=msg.thread_id, subject=msg.subject, sender=msg.sender.display() if msg.sender else None, category=data["category"],
                               priority=data["priority"], action_required=data["action_required"], reason=data["reason"], deadline_text=data["deadline_text"],
                               has_attachments=msg.has_attachments, attachment_names=[x.filename for x in msg.attachments][:10],
                               suspicious=bool(signals), signals=signals, cached=cached)

    async def classify_messages(self, user_id: ObjectId, account: AccountRef, messages: list[Message]) -> list[a.ClassifiedOut]:
        cats = self.categories()
        conn = ObjectId(account.connection_id)
        out: dict[str, a.ClassifiedOut] = {}
        todo: list[Message] = []
        for m in messages:
            hit = await self._cache.find_one(user_id, {"connection_id": conn, "thread_id": m.thread_id, "kind": "classification", "version": f"{m.id}:{PROMPT_VERSION}"})
            if hit:
                out[m.id] = self._view(m, hit["data"], cached=True)
            else:
                todo.append(m)
        if todo:
            blocks = "\n\n".join(email_block(m, i, EXCERPT) for i, m in enumerate(todo, start=1))
            prompt = CLASSIFY_USER.format(owner=account.email, emails=blocks)
            system = CLASSIFY_SYSTEM.format(categories=", ".join(cats))
            async with self._audit.track(user_id, "classify", account) as info:
                with private_trace():
                    draft = await self._llm.structured(a.ClassificationDraft, [SystemMessage(content=system), HumanMessage(content=prompt)])
                info["count"] = len(todo)
            by_id = {i.message_id: i for i in draft.items}
            for m in todo:
                item = by_id.get(m.id)
                if item is None:
                    continue  # the model skipped it: it is simply not classified (never guessed)
                data = validate_item(item, m, cats)
                await self._cache.insert(user_id, {"connection_id": conn, "thread_id": m.thread_id, "kind": "classification", "version": f"{m.id}:{PROMPT_VERSION}", "data": data})
                out[m.id] = self._view(m, data, cached=False)
        return [out[m.id] for m in messages if m.id in out]

    async def classify(self, user_id: ObjectId, message_ids: list[str], account_hint: str | None = None) -> tuple[AccountRef, list[a.ClassifiedOut]]:
        ids = list(dict.fromkeys(check_id(i, "message") for i in message_ids))
        if not ids:
            raise ToolValidationError("Give at least one message to classify.")
        account = await self._search._accounts.resolve(user_id, account_hint)
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def fetch(mid: str) -> Message:
            async with gate:
                async with self._audit.track(user_id, "get_message", account, message_id=mid):
                    return await self._search._provider().get_message(account, mid)
        messages = await asyncio.gather(*(fetch(i) for i in ids[:20]))
        return account, await self.classify_messages(user_id, account, list(messages))

    async def important(self, user_id: ObjectId, *, days: int = 7, limit: int = 10, account_hint: str | None = None) -> tuple[AccountRef, list[a.ClassifiedOut], int, bool]:
        """A bounded scan of recent inbox mail (at most 30 messages), classified, keeping what is high priority or needs action."""
        after = (utcnow().date() - timedelta(days=days)).isoformat()
        account, summaries, more = await self._search.collect(user_id, SearchQuery(folder="inbox", after=after, page_size=30), max_items=30, account_hint=account_hint)
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def fetch(mid: str) -> Message:
            async with gate:
                async with self._audit.track(user_id, "get_message", account, message_id=mid):
                    return await self._search._provider().get_message(account, mid)
        messages = list(await asyncio.gather(*(fetch(s.id) for s in summaries)))
        classified = await self.classify_messages(user_id, account, messages)
        keep = [c for c in classified if c.priority == "high" or c.action_required]
        order = {"high": 0, "medium": 1, "low": 2}
        keep.sort(key=lambda c: (order[c.priority], not c.action_required))
        return account, keep[:limit], len(summaries), more

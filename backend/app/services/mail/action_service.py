"""Action-item extraction and conversion.

Extraction FINDS candidate actions in a conversation and stores them as open suggestions with the source thread and message ids and a
verified quote. It never creates a task, reminder or event: converting one is a separate, explicit user action (REST or a chat request) that
goes through the Planner. Commitments, requests and suggestions are kept apart; a responsible person is only recorded when the text names them;
repeated analysis of the same email never creates the same item twice (unique dedupe key).
"""
import hashlib
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.core.errors import EmailStateError, ProviderNotConnectedError, RecordNotFoundError, ToolValidationError
from app.core.logging import audit
from app.core.tracing import private_trace
from app.learning.safety import normalize
from app.mail.dates import resolve_deadline
from app.mail.providers.base import Thread
from app.mail.safety import email_block
from app.prompts.mail import ACTIONS_SYSTEM, ACTIONS_USER
from app.repositories.owned import OwnedRepository
from app.schemas import mail_analysis as a
from app.schemas.planner import ReminderCreateIn, TaskCreateIn
from app.services.llm_service import LLMProvider
from app.services.mail.audit_log import MailAudit
from app.services.mail.search_service import SearchService
from app.services.mail.thread_service import locate
from app.services.planner_service import PlannerService
from app.services.refs import is_object_id
from app.utils.time import utcnow

KINDS = ("commitment", "request", "suggestion")
DIRECTIONS = {"mine": "mine", "theirs": "theirs", "shared": "unclear", "unclear": "unclear", "": "unclear"}
PER_MESSAGE = 6000


def dedupe_key(connection_id: str, thread_id: str, message_id: str | None, text: str, kind: str) -> str:
    raw = f"{connection_id}|{thread_id}|{message_id or ''}|{kind}|{normalize(text)[:120]}"
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def clear_responsible(name: str, quote: str, thread: Thread) -> str | None:
    """Only a person the text actually names. A name that appears nowhere in the quote or the participants is dropped (never invented)."""
    if not name:
        return None
    n = normalize(name)
    people = {normalize(p.name or "") for m in thread.messages for p in [m.sender, *m.to, *m.cc] if p} | {p.email.split("@")[0].lower() for m in thread.messages for p in [m.sender, *m.to, *m.cc] if p}
    if n in ("i", "me", "we", "you", "someone", "team"):
        return None
    return name if (n in normalize(quote) or any(n and (n in person or person in n) for person in people if person)) else None


class ActionService:
    def __init__(self, search: SearchService, items: OwnedRepository, planner: PlannerService, users: Any, audit_log: MailAudit, llm: LLMProvider) -> None:
        self._search = search
        self._items = items
        self._planner = planner
        self._users = users
        self._audit = audit_log
        self._llm = llm

    # ------------------------------------------------------------------ extraction
    async def extract(self, user_id: ObjectId, thread_id: str, account_hint: str | None = None) -> tuple[list[dict[str, Any]], int, int]:
        """(items for this thread, how many are NEW, how many model claims were dropped for lacking a real quote)."""
        account, thread = await self._search.get_thread(user_id, thread_id, account_hint)
        emails = "\n\n".join(email_block(m, i, PER_MESSAGE) for i, m in enumerate(thread.messages, start=1))
        prompt = ACTIONS_USER.format(owner=account.email, today=utcnow().date().isoformat(), emails=emails)
        async with self._audit.track(user_id, "extract_actions", account, thread_id=thread_id):
            with private_trace():
                draft = await self._llm.structured(a.ActionsDraft, [SystemMessage(content=ACTIONS_SYSTEM), HumanMessage(content=prompt)])
        by_id = {m.id: m for m in thread.messages}
        dropped = new = 0
        for it in draft.items:
            mid = locate(it.quote, it.message_id, thread) if it.text and it.quote else None
            if mid is None:
                dropped += 1  # nothing in the mail backs it up
                continue
            kind = it.kind if it.kind in KINDS else "request"
            ref = (by_id[mid].date or utcnow()).date()
            deadline_text = it.deadline_text if it.deadline_text and normalize(it.deadline_text) in normalize(it.quote + " " + by_id[mid].body_text) else None
            suggested = it.suggested_date_text if it.suggested_date_text and normalize(it.suggested_date_text) in normalize(it.quote + " " + by_id[mid].body_text) else None
            resolved = resolve_deadline(deadline_text, ref)
            doc = await self._items.insert(user_id, {
                "dedupe_key": dedupe_key(account.connection_id, thread_id, mid, it.text, kind), "connection_id": ObjectId(account.connection_id), "account": account.email,
                "thread_id": thread_id, "message_id": mid, "text": it.text, "kind": kind, "direction": DIRECTIONS.get(it.direction, "unclear"), "quote": it.quote,
                "deadline_text": deadline_text, "deadline_date": resolved.isoformat() if resolved else None, "suggested_date_text": suggested,
                "responsible": clear_responsible(it.responsible, it.quote, thread), "status": "open", "converted_to": None, "origin": "generated"})
            new += 1 if doc is not None else 0
        rows = await self._items.list(user_id, {"thread_id": thread_id, "connection_id": ObjectId(account.connection_id)}, sort="created_at", direction=1, limit=100)
        return rows, new, dropped

    # ------------------------------------------------------------------ follow-up reminders (one per thread, however often it is analysed)
    async def follow_up_item(self, user_id: ObjectId, *, connection_id: str, account: str, thread_id: str, message_id: str, subject: str) -> dict[str, Any]:
        """The single tracked follow-up item for a thread (created on first use). Repeated calls return the same item, so a reminder is never duplicated."""
        key = dedupe_key(connection_id, thread_id, None, "followup", "followup")
        created = await self._items.insert(user_id, {
            "dedupe_key": key, "connection_id": ObjectId(connection_id), "account": account, "thread_id": thread_id, "message_id": message_id,
            "text": f"Follow up on \u201c{subject[:150]}\u201d", "kind": "commitment", "direction": "mine", "quote": subject[:300], "deadline_text": None, "deadline_date": None,
            "suggested_date_text": None, "responsible": None, "status": "open", "converted_to": None, "origin": "follow_up"})
        if created is not None:
            return created
        existing = await self._items.find_one(user_id, {"dedupe_key": key})
        assert existing is not None
        return existing

    async def followup_thread_ids(self, user_id: ObjectId, connection_id: str) -> set[str]:
        rows = await self._items.list(user_id, {"origin": "follow_up", "status": "converted", "connection_id": ObjectId(connection_id)}, limit=200)
        return {r["thread_id"] for r in rows}

    async def open_commitments(self, user_id: ObjectId, *, limit: int = 30) -> list[dict[str, Any]]:
        rows = await self._items.list(user_id, {"status": "open", "kind": "commitment", "direction": "mine", "origin": "generated"}, limit=limit)
        return rows

    # ------------------------------------------------------------------ read / dismiss
    async def list_items(self, user_id: ObjectId, *, status: str | None = None, thread_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if status:
            query["status"] = status
        if thread_id:
            query["thread_id"] = thread_id
        return await self._items.list(user_id, query, limit=limit)

    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._items.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    async def dismiss(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self.get(user_id, ref)
        if doc["status"] == "open":
            await self._items.set(user_id, doc["_id"], {"status": "dismissed"}, expect={"status": "open"})
        return await self.get(user_id, ref)

    # ------------------------------------------------------------------ conversion (explicit user action only)
    async def _timezone(self, user_id: ObjectId) -> str:
        user = await self._users.get_by_id(user_id)
        return user.preferences.timezone if user else "UTC"

    async def _claim(self, user_id: ObjectId, doc: dict[str, Any], target: dict[str, Any]) -> None:
        if not await self._items.set(user_id, doc["_id"], {"status": "converted", "converted_to": target, "converted_at": utcnow()}, expect={"status": "open"}):
            raise EmailStateError("That action item was already converted or dismissed.")

    async def to_task(self, user_id: ObjectId, ref: str, *, due_date: str | None = None, priority: str = "medium") -> tuple[dict[str, Any], Any]:
        doc = await self.get(user_id, ref)
        if doc["status"] != "open":
            raise EmailStateError("That action item was already converted or dismissed.")
        due = due_date or doc.get("deadline_date")
        try:
            data = TaskCreateIn(title=doc["text"][:200], description=f"From an email conversation ({doc['account']}, thread {doc['thread_id']}). Source: “{doc['quote'][:300]}”",
                                due_date=due, priority=priority)
        except ValidationError as exc:
            raise ToolValidationError("That due date or priority is not valid.") from exc
        await self._claim(user_id, doc, {"kind": "task", "pending": True})  # claim first: a double click can never create two tasks
        try:
            task = await self._planner.create_task(user_id, await self._timezone(user_id), data)
        except Exception:
            await self._items.set(user_id, doc["_id"], {"status": "open", "converted_to": None})  # release the claim: nothing was created
            raise
        await self._items.set(user_id, doc["_id"], {"converted_to": {"kind": "task", "id": str(task.id)}})
        audit("email_action_converted", user_id=str(user_id), item_id=str(doc["_id"]), to="task")
        return await self.get(user_id, ref), task

    async def to_reminder(self, user_id: ObjectId, ref: str, *, remind_at: str) -> tuple[dict[str, Any], Any]:
        doc = await self.get(user_id, ref)
        if doc["status"] != "open":
            raise EmailStateError("That action item was already converted or dismissed.")
        try:
            data = ReminderCreateIn(message=f"Email: {doc['text']}"[:300], frequency="once", remind_at=remind_at)
        except ValidationError as exc:
            raise ToolValidationError("That reminder time is not valid. Use a date and time such as 2026-11-27T09:00.") from exc
        await self._claim(user_id, doc, {"kind": "reminder", "pending": True})
        try:
            reminder = await self._planner.create_reminder(user_id, await self._timezone(user_id), data)
        except Exception:
            await self._items.set(user_id, doc["_id"], {"status": "open", "converted_to": None})
            raise
        await self._items.set(user_id, doc["_id"], {"converted_to": {"kind": "reminder", "id": str(reminder.id)}})
        audit("email_action_converted", user_id=str(user_id), item_id=str(doc["_id"]), to="reminder")
        return await self.get(user_id, ref), reminder

    async def to_event(self, user_id: ObjectId, ref: str) -> None:
        """Calendar events need a connected calendar provider. None exists yet, so this says so instead of pretending."""
        await self.get(user_id, ref)
        raise ProviderNotConnectedError("Calendar is not connected, so I cannot create an event. I can turn this into a task or a reminder instead.")

    @staticmethod
    def view(d: dict[str, Any]) -> a.ActionItemOut:
        return a.ActionItemOut(id=str(d["_id"]), text=d["text"], kind=d["kind"], direction=d["direction"], quote=d["quote"], thread_id=d["thread_id"], message_id=d.get("message_id"),
                               account=d["account"], deadline_text=d.get("deadline_text"), deadline_date=d.get("deadline_date"), suggested_date_text=d.get("suggested_date_text"),
                               responsible=d.get("responsible"), status=d["status"], converted_to=d.get("converted_to"), created_at=d["created_at"])

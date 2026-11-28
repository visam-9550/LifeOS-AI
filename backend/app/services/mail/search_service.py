"""Mailbox search, message and thread retrieval. Everything is bounded and goes through the provider contract.

Searches are built from validated fields (never a model-written query), return at most one provider page per call, and every call is
audited. Nothing here copies mail into MongoDB: results are read from the provider and handed back.
"""
import asyncio
from typing import Any

from bson import ObjectId

from app.core.config import Settings
from app.core.errors import ToolValidationError
from app.mail import safety
from app.mail.providers.base import AccountRef, Message, MessageSummary, SearchPage, SearchQuery, Thread
from app.mail.providers.registry import EmailProviderRegistry
from app.schemas import mail_read as r
from app.services.mail.account_service import AccountService
from app.services.mail.audit_log import MailAudit


def check_id(value: str, what: str = "email") -> str:
    if not safety.valid_provider_id(value):
        raise ToolValidationError(f"That {what} id is not valid.")
    return value


def address_out(a) -> r.AddressOut | None:
    return r.AddressOut(email=a.email, name=a.name) if a else None


def summary_out(s: MessageSummary) -> r.MessageSummaryOut:
    return r.MessageSummaryOut(id=s.id, thread_id=s.thread_id, subject=s.subject, sender=address_out(s.sender), to=[address_out(a) for a in s.to],
                               date=s.date, snippet=s.snippet, unread=s.unread, starred=s.starred, has_attachments=s.has_attachments, labels=s.labels)


def message_out(msg: Message) -> r.MessageOut:
    return r.MessageOut(**summary_out(msg).model_dump(), cc=[address_out(a) for a in msg.cc], body_text=msg.body_text, body_truncated=msg.body_truncated,
                        attachments=[r.AttachmentOut(id=a.id, message_id=a.message_id, filename=a.filename, content_type=a.content_type, size=a.size,
                                                     warning=safety.risky_attachment(a.filename, a.content_type), readable=safety.readable_attachment(a))
                                     for a in msg.attachments],
                        signals=[r.SignalOut(**s) for s in safety.suspicion_signals(msg)])


class SearchService:
    def __init__(self, settings: Settings, accounts: AccountService, registry: EmailProviderRegistry, audit: MailAudit) -> None:
        self._s = settings
        self._accounts = accounts
        self._registry = registry
        self._audit = audit

    def _provider(self, name: str = "gmail"):
        return self._registry.get(name)

    async def search(self, user_id: ObjectId, query: SearchQuery, account_hint: str | None = None) -> tuple[AccountRef, SearchPage]:
        account = await self._accounts.resolve(user_id, account_hint)
        query = query.model_copy(update={"page_size": min(query.page_size, 50)})
        async with self._audit.track(user_id, "search", account) as info:
            page = await self._provider().search(account, query)
            info["count"] = len(page.items)
        return account, page

    async def collect(self, user_id: ObjectId, query: SearchQuery, *, max_items: int, account_hint: str | None = None) -> tuple[AccountRef, list[MessageSummary], bool]:
        """Several pages, up to `max_items` and `email_search_max_pages`: the ONLY way more than one page is ever pulled. Returns (account, items, more_exists)."""
        account = await self._accounts.resolve(user_id, account_hint)
        items: list[MessageSummary] = []
        token = None
        async with self._audit.track(user_id, "search_bulk", account) as info:
            for _ in range(self._s.email_search_max_pages):
                page = await self._provider().search(account, query.model_copy(update={"page_token": token, "page_size": min(query.page_size, 50)}))
                items.extend(page.items)
                token = page.next_page_token
                if len(items) >= max_items or not token:
                    break
            more = bool(token) or len(items) > max_items
            info["count"] = min(len(items), max_items)
        return account, items[:max_items], more

    async def get_message(self, user_id: ObjectId, message_id: str, account_hint: str | None = None) -> tuple[AccountRef, Message]:
        check_id(message_id, "message")
        account = await self._accounts.resolve(user_id, account_hint)
        async with self._audit.track(user_id, "get_message", account, message_id=message_id):
            return account, await self._provider().get_message(account, message_id)

    async def mailbox_counts(self, user_id: ObjectId, account_hint: str | None = None) -> tuple[AccountRef, dict[str, int]]:
        account = await self._accounts.resolve(user_id, account_hint)
        async with self._audit.track(user_id, "mailbox_counts", account):
            return account, await self._provider().mailbox_counts(account)

    async def get_messages(self, user_id: ObjectId, account: AccountRef, ids: list[str], *, concurrency: int = 6) -> list[Message]:
        """Several messages by id for an already-resolved account, a few at a time (bounded by the caller's id list). Each read is audited."""
        gate = asyncio.Semaphore(concurrency)

        async def one(mid: str) -> Message:
            async with gate:
                async with self._audit.track(user_id, "get_message", account, message_id=mid):
                    return await self._provider().get_message(account, mid)
        return list(await asyncio.gather(*(one(i) for i in ids)))

    async def get_thread(self, user_id: ObjectId, thread_id: str, account_hint: str | None = None) -> tuple[AccountRef, Thread]:
        check_id(thread_id, "conversation")
        account = await self._accounts.resolve(user_id, account_hint)
        async with self._audit.track(user_id, "get_thread", account, thread_id=thread_id) as info:
            thread = await self._provider().get_thread(account, thread_id, max_messages=self._s.email_thread_max_messages)
            info["count"] = len(thread.messages)
        return account, thread

    async def find_threads(self, user_id: ObjectId, *, person: str | None, about: str | None, account_hint: str | None = None,
                           limit: int = 5) -> tuple[AccountRef, list[MessageSummary]]:
        """Real conversations matching a person and/or topic: one entry per thread, newest first, at most `limit`. Looks at mail from them and mail to them."""
        if not (person and person.strip()) and not (about and about.strip()):
            raise ToolValidationError("Tell me which conversation: give a person or a topic.")
        found: dict[str, MessageSummary] = {}
        account = await self._accounts.resolve(user_id, account_hint)
        for field in (("sender", "recipient") if person and person.strip() else (None,)):
            query = SearchQuery(text=about or None, page_size=15, **({field: person} if field else {}))
            async with self._audit.track(user_id, "find_threads", account) as info:
                page = await self._provider().search(account, query)
                info["count"] = len(page.items)
            for m in page.items:
                found.setdefault(m.thread_id, m)
        ordered = sorted(found.values(), key=lambda m: m.date.timestamp() if m.date else 0, reverse=True)
        return account, ordered[:limit]

    async def list_attachments(self, user_id: ObjectId, message_id: str, account_hint: str | None = None) -> tuple[AccountRef, list[Any]]:
        check_id(message_id, "message")
        account = await self._accounts.resolve(user_id, account_hint)
        async with self._audit.track(user_id, "list_attachments", account, message_id=message_id):
            return account, await self._provider().list_attachments(account, message_id)

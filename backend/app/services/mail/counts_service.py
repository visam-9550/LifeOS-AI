"""The numbers shown beside the Email folders and tabs.

Mailbox totals come from the provider itself (Gmail keeps exact label totals; no mail is read for them). Action items, drafts and important emails are counted
from LifeOS records. Follow-ups need a bounded look at recent conversations, so that number is cached for a few minutes. Every part is independent: one that
fails (or is slow) is reported as unknown instead of failing the others.
"""
import asyncio
import time
from typing import Any

from bson import ObjectId

from app.core.config import Settings
from app.repositories.owned import OwnedRepository
from app.schemas import mail_extras as x
from app.services.mail.search_service import SearchService

FOLLOW_UP_TTL = 600  # seconds
PART_TIMEOUT = 25.0
ACTIVE_DRAFTS = ["GENERATED", "PENDING_REVIEW", "APPROVED", "FAILED", "UNKNOWN"]


class MailCounts:
    def __init__(self, settings: Settings, search: SearchService, action_items: OwnedRepository, drafts: OwnedRepository, priority: Any, followups: Any) -> None:
        self._s = settings
        self._search = search
        self._items = action_items
        self._drafts = drafts
        self._priority = priority
        self._followups = followups
        self._follow_cache: dict[tuple[str, str], tuple[float, int]] = {}
        self._pending: dict[tuple[str, str], asyncio.Task] = {}  # follow-up counts being worked out in the background

    async def _part(self, coro: Any) -> Any:
        try:
            return await asyncio.wait_for(coro, PART_TIMEOUT)
        except Exception:  # noqa: BLE001  a count is a nicety: unknown, never an error page
            return None

    async def _follow_ups(self, user_id: ObjectId, connection_id: str) -> int:
        key = (str(user_id), connection_id)
        hit = self._follow_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        out = await self._followups.overview(user_id, days=self._s.email_followup_days, account_hint=connection_id)
        value = len(out.awaiting_your_reply) + len(out.awaiting_their_reply)
        self._follow_cache[key] = (time.monotonic() + FOLLOW_UP_TTL, value)
        return value

    def _follow_ups_soon(self, user_id: ObjectId, connection_id: str) -> int | None:
        """The cached follow-up count, or None while it is being worked out in the background (it needs a look at recent conversations, which takes
        seconds; the other numbers should not wait for it). The next request picks it up."""
        key = (str(user_id), connection_id)
        hit = self._follow_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        task = self._pending.get(key)
        if task is None or task.done():
            task = asyncio.create_task(self._follow_ups(user_id, connection_id))
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # a failure is just "unknown"; never an unhandled-task warning
            self._pending[key] = task
        return None

    async def _important(self, user_id: ObjectId, connection_id: str) -> int:
        out = await self._priority.results(user_id, connection_id, days=14)
        return sum(1 for i in out.items if i.is_important and (i.matches_preferences or not out.configured))

    async def counts(self, user_id: ObjectId, account_hint: str | None = None, *, refresh_follow_ups: bool = False) -> x.MailCountsOut:
        account = await self._search._accounts.resolve(user_id, account_hint)
        conn = account.connection_id
        if refresh_follow_ups:
            self._follow_cache.pop((str(user_id), conn), None)
        mailbox, actions, drafts, important = await asyncio.gather(
            self._part(self._search.mailbox_counts(user_id, conn)),
            self._part(self._items.count(user_id, {"status": "open", "origin": {"$ne": "follow_up"}, "connection_id": ObjectId(conn)})),
            self._part(self._drafts.count(user_id, {"status": {"$in": ACTIVE_DRAFTS}})),
            self._part(self._important(user_id, conn)),
        )
        follow = self._follow_ups_soon(user_id, conn)
        return x.MailCountsOut(account=account.email, mailbox=(mailbox[1] if mailbox else {}), action_items=actions, drafts=drafts, important=important, follow_ups=follow)

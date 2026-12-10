"""In-app notifications (the bell in the top bar): reminders that came due, tasks that are due, and similar alerts.

Each notification belongs to one user and has a dedupe key, so the scheduler can safely retry (or several workers can run) without ever showing
the same alert twice. Old notifications expire automatically (TTL index on `expires_at`).
"""
from datetime import timedelta
from typing import Any, Literal

from bson import ObjectId
from pydantic import BaseModel

from app.repositories.owned import OwnedRepository
from app.utils.time import utcnow

KEEP_DAYS = 60
Kind = Literal["reminder", "task_due", "info"]


class NotificationOut(BaseModel):
    id: str
    kind: str
    title: str
    body: str | None = None
    link: str | None = None
    created_at: Any
    read: bool


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class NotificationService:
    def __init__(self, repo: OwnedRepository) -> None:
        self._repo = repo

    async def notify(self, user_id: ObjectId, *, kind: Kind, title: str, body: str | None = None, link: str | None = None,
                     dedupe_key: str) -> bool:
        """True when a new notification was created (False: this exact alert already exists)."""
        doc = await self._repo.insert(user_id, {"kind": kind, "title": title[:200], "body": (body or None) and body[:500], "link": link,
                                                "dedupe_key": dedupe_key, "read_at": None, "expires_at": utcnow() + timedelta(days=KEEP_DAYS)})
        return doc is not None

    @staticmethod
    def _out(d: dict[str, Any]) -> NotificationOut:
        return NotificationOut(id=str(d["_id"]), kind=d["kind"], title=d["title"], body=d.get("body"), link=d.get("link"), created_at=d["created_at"],
                               read=d.get("read_at") is not None)

    async def list(self, user_id: ObjectId, *, limit: int = 30, unread_only: bool = False) -> NotificationListOut:
        query = {"read_at": None} if unread_only else {}
        items = await self._repo.list(user_id, query, sort="created_at", direction=-1, limit=limit)
        return NotificationListOut(items=[self._out(d) for d in items], unread=await self._repo.count(user_id, {"read_at": None}))

    async def mark_read(self, user_id: ObjectId, notification_id: ObjectId) -> bool:
        return await self._repo.set(user_id, notification_id, {"read_at": utcnow()})

    async def mark_all_read(self, user_id: ObjectId) -> int:
        n = 0
        for d in await self._repo.list(user_id, {"read_at": None}, limit=500):
            n += int(await self._repo.set(user_id, d["_id"], {"read_at": utcnow()}))
        return n

    async def delete(self, user_id: ObjectId, notification_id: ObjectId) -> bool:
        return await self._repo.delete(user_id, notification_id)

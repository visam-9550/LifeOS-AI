"""Optional: reminders mirrored into Google Calendar, so the user's phone alerts them even when LifeOS is closed.

When the user turns on "Add my reminders to Google Calendar" (and Calendar is connected with edit permission), every active reminder gets one
Google event on the primary calendar: 15 minutes long, at the reminder's time, repeating like the reminder, with a pop-up alert at the start. The
event's id is stored on the reminder; changing, cancelling or deleting the reminder updates or removes its event. Syncing never blocks the reminder
itself: a failure is recorded on the reminder (`calendar_sync_error`) and the reminder still works in LifeOS.
"""
import logging
from typing import Any, Literal

from bson import ObjectId

from app.models.planner import Reminder
from app.schemas.calendar import EventCreateIn
from app.utils.recurrence import get_zone

log = logging.getLogger("lifeos.reminders")
REPEAT = {"once": "none", "daily": "daily", "weekly": "weekly", "monthly": "monthly"}
Action = Literal["created", "updated", "cancelled", "deleted"]


class ReminderCalendarSync:
    def __init__(self, calendar: Any, users: Any, reminders_col: Any) -> None:
        self._calendar = calendar
        self._users = users
        self._col = reminders_col

    async def enabled(self, user_id: ObjectId) -> bool:
        user = await self._users.get_by_id(user_id)
        if not user or not getattr(user.preferences, "sync_reminders_to_calendar", False):
            return False
        try:
            status = await self._calendar.status(user_id)
        except Exception:  # noqa: BLE001
            return False
        return status.connected and status.access == "read_write" and not status.needs_reauth

    async def _remove(self, user_id: ObjectId, doc: dict[str, Any]) -> None:
        ref = doc.get("google_event")
        if not ref:
            return
        try:
            await self._calendar.delete_event(user_id, ref["calendar_id"], ref["event_id"], notify=False)
        except Exception as exc:  # noqa: BLE001  already gone, or Calendar disconnected: nothing more to do
            log.info("reminder event removal skipped: %s", type(exc).__name__)
        await self._col.update_one({"_id": doc["_id"], "user_id": user_id}, {"$set": {"google_event": None}})

    async def on_change(self, user_id: ObjectId, reminder: Reminder, action: Action) -> None:
        doc = await self._col.find_one({"_id": reminder.id, "user_id": user_id}) or {"_id": reminder.id, "google_event": None}
        if action != "created":
            await self._remove(user_id, doc)
        if action in ("created", "updated") and reminder.status == "active" and reminder.next_run_at and await self.enabled(user_id):
            await self._add(user_id, reminder)

    async def _add(self, user_id: ObjectId, r: Reminder) -> None:
        try:
            local = r.next_run_at.astimezone(get_zone(r.timezone or "UTC")).replace(tzinfo=None)
            data = EventCreateIn(title=f"Reminder: {r.message}"[:300], start=local.isoformat(timespec="minutes"), duration_minutes=15, reminders=[0],
                                 repeat=REPEAT[r.frequency], description="Added by LifeOS AI reminders. Change or cancel the reminder in LifeOS.")
            event = await self._calendar.create_event(user_id, data, idempotency_key=f"reminder:{r.id}:{r.next_run_at.isoformat()}:{r.frequency}")
            await self._col.update_one({"_id": r.id, "user_id": user_id},
                                       {"$set": {"google_event": {"calendar_id": event.calendar_id, "event_id": event.id}, "calendar_sync_error": None}})
        except Exception as exc:  # noqa: BLE001  the reminder itself keeps working in LifeOS
            log.warning("reminder calendar sync failed: %s", type(exc).__name__)
            await self._col.update_one({"_id": r.id, "user_id": user_id}, {"$set": {"calendar_sync_error": getattr(exc, "message", None) or type(exc).__name__}})

    async def sync_all(self, user_id: ObjectId) -> int:
        n = 0
        for doc in await self._col.find({"user_id": user_id, "status": "active"}).to_list(length=500):
            await self._remove(user_id, doc)
            r = Reminder.model_validate(doc)
            await self._add(user_id, r)
            n += 1
        return n

    async def unsync_all(self, user_id: ObjectId) -> int:
        n = 0
        for doc in await self._col.find({"user_id": user_id}).to_list(length=1000):
            if doc.get("google_event"):
                await self._remove(user_id, doc)
                n += 1
        return n

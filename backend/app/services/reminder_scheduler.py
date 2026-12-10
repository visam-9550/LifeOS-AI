"""Reminder delivery: a background loop that fires reminders when they come due and alerts about tasks that are due.

Every tick it scans (across users, on the `due_scan` index) for active reminders whose `next_run_at` has passed. Each one is CLAIMED with an
atomic update conditioned on the old `next_run_at`, so with several API workers each occurrence is delivered exactly once; then a notification is
created (deduplicated per occurrence). A one-time reminder becomes "completed"; a recurring one moves to its next occurrence. If the server was
down, a recurring reminder alerts once for the missed time and continues from the next future occurrence (no flood of old alerts).

Timed tasks (a due time, not just a date) alert once when they fall due.
"""
import asyncio
import logging
from datetime import datetime, time, timedelta
from typing import Any

from app.core.config import Settings
from app.core.logging import audit
from app.services.notification_service import NotificationService
from app.utils.recurrence import Rule, get_zone, next_occurrence
from app.utils.time import utcnow

log = logging.getLogger("lifeos.reminders")
BATCH = 200
TASK_LOOKBACK = timedelta(days=1)  # an overdue task older than this does not alert (it was due before delivery existed)


def _fmt(when: datetime, tz: str) -> str:
    try:
        return f"{when.astimezone(get_zone(tz)):%a %d %b, %H:%M}"
    except ValueError:
        return f"{when:%a %d %b, %H:%M} UTC"


class ReminderScheduler:
    def __init__(self, settings: Settings, reminders: Any, tasks: Any, users: Any, notifications: NotificationService) -> None:
        self._s = settings
        self._reminders = reminders  # raw collections: the scan is deliberately cross-user
        self._tasks = tasks
        self._users = users
        self._notify = notifications
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ one pass
    async def tick(self, now: datetime | None = None) -> dict[str, int]:
        now = now or utcnow()
        fired = await self._fire_reminders(now)
        due = await self._fire_tasks(now)
        return {"reminders": fired, "tasks": due}

    async def _fire_reminders(self, now: datetime) -> int:
        docs = await self._reminders.find({"status": "active", "next_run_at": {"$lte": now}}).sort("next_run_at", 1).limit(BATCH).to_list(length=BATCH)
        fired = 0
        for r in docs:
            when: datetime = r["next_run_at"]
            if r["frequency"] == "once":
                changes = {"status": "completed", "next_run_at": None, "last_run_at": when, "updated_at": now}
            else:
                try:
                    zone = get_zone(r.get("timezone") or "UTC")
                except ValueError:
                    zone = get_zone("UTC")
                hh, mm = (r.get("at_time") or "09:00").split(":")
                rule = Rule(r["frequency"], time(int(hh), int(mm)), r.get("weekday"), r.get("day_of_month"))
                changes = {"next_run_at": next_occurrence(rule, zone, now), "last_run_at": when, "updated_at": now}
            claimed = await self._reminders.update_one({"_id": r["_id"], "status": "active", "next_run_at": when}, {"$set": changes})
            if not getattr(claimed, "modified_count", 0):
                continue  # another worker delivered it
            late = now - when > timedelta(minutes=10)
            body = (f"Was due {_fmt(when, r.get('timezone') or 'UTC')}" if late else None)
            if r["frequency"] != "once" and changes.get("next_run_at"):
                body = ((body + " · ") if body else "") + f"Next: {_fmt(changes['next_run_at'], r.get('timezone') or 'UTC')}"
            if await self._notify.notify(r["user_id"], kind="reminder", title=f"Reminder: {r['message']}", body=body, link="/calendar?view=agenda",
                                         dedupe_key=f"reminder:{r['_id']}:{when.isoformat()}"):
                fired += 1
                audit("reminder_delivered", user_id=str(r["user_id"]), reminder_id=str(r["_id"]), late=late)
        return fired

    async def _fire_tasks(self, now: datetime) -> int:
        docs = await self._tasks.find({"status": "open", "due_date_only": False, "due_notified_at": None,
                                       "due_at": {"$lte": now, "$gte": now - TASK_LOOKBACK}}).limit(BATCH).to_list(length=BATCH)
        fired = 0
        for t in docs:
            claimed = await self._tasks.update_one({"_id": t["_id"], "due_notified_at": None}, {"$set": {"due_notified_at": now}})
            if not getattr(claimed, "modified_count", 0):
                continue
            if await self._notify.notify(t["user_id"], kind="task_due", title=f"Task due: {t['title']}", body=None, link="/calendar?view=agenda",
                                         dedupe_key=f"task:{t['_id']}:{t['due_at'].isoformat()}"):
                fired += 1
        return fired

    # ------------------------------------------------------------------ background loop
    def start(self) -> None:
        if self._task is None and self._s.reminder_delivery_enabled:
            self._task = asyncio.create_task(self._run(), name="reminder-scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001  a bad pass must never stop delivery
                log.exception("reminder scheduler pass failed")
            await asyncio.sleep(self._s.reminder_poll_seconds)

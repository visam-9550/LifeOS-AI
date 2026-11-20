"""Planner business logic: tasks, plans and reminders. Used by both the planner tools and the REST API."""
from datetime import datetime, time, timedelta
from typing import Any

from bson import ObjectId

from app.core.errors import ToolValidationError
from app.models.planner import Reminder, Task
from app.repositories.planner_repository import ReminderRepository, TaskRepository
from app.schemas.planner import (PlanCreateIn, ReminderCreateIn, ReminderPatch, TaskCreateIn, TaskPatch)
from app.services.refs import choose_one, is_object_id
from app.utils.recurrence import Rule, get_zone, next_occurrence, parse_clock, parse_weekday, parse_when
from app.utils.time import utcnow

# Reminders are stored with a computed next_run_at, but nothing fires them until the Phase 6 scheduler exists.
# The notice below is shown to users so a saved reminder is never presented as an active notification.
REMINDER_DELIVERY_ACTIVE = False
DELIVERY_NOTICE = "Notifications are not active yet: it is saved in your reminders list but will not alert you."
DEFAULT_REMINDER_TIME = "09:00"


class PlannerService:
    def __init__(self, tasks: TaskRepository, reminders: ReminderRepository) -> None:
        self._tasks = tasks
        self._reminders = reminders

    # ------------------------------------------------------------------ tasks
    async def create_task(self, user_id: ObjectId, tz: str, data: TaskCreateIn, *, plan: str | None = None,
                          due_override: tuple[datetime, bool] | None = None) -> Task:
        due_at, date_only = due_override or (parse_when(data.due_date, get_zone(tz)) if data.due_date else (None, False))
        return await self._tasks.create(user_id, {
            "title": data.title, "description": data.description, "priority": data.priority, "due_at": due_at,
            "due_date_only": date_only, "plan": plan})

    async def update_task(self, user_id: ObjectId, tz: str, ref: str, patch: TaskPatch) -> Task:
        task = await self._resolve_task(user_id, ref, ["open", "done"])
        return await self.update_task_by_id(user_id, tz, task.id, patch)

    async def update_task_by_id(self, user_id: ObjectId, tz: str, task_id: ObjectId, patch: TaskPatch) -> Task:
        changes: dict[str, Any] = {k: v for k, v in patch.model_dump(exclude_none=True).items() if k != "due_date"}
        if "title" in changes:
            changes["title"] = " ".join(changes["title"].split())
        if patch.due_date is not None:
            changes["due_at"], changes["due_date_only"] = parse_when(patch.due_date, get_zone(tz))
        updated = await self._tasks.update(user_id, task_id, changes, "updated")
        if updated is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("I couldn't find that task.")
        return updated

    async def complete_task(self, user_id: ObjectId, ref: str) -> Task:
        task = await self._resolve_task(user_id, ref, ["open", "done"])
        if task.status == "done":
            return task  # idempotent
        now = utcnow()
        done = await self._tasks.update(user_id, task.id, {"status": "done", "completed_at": now}, "completed")
        assert done is not None
        return done

    async def delete_task(self, user_id: ObjectId, ref: str) -> Task:
        task = await self._resolve_task(user_id, ref, ["open", "done"])
        await self._tasks.delete(user_id, task.id)
        return task

    async def delete_task_by_id(self, user_id: ObjectId, task_id: ObjectId) -> bool:
        return await self._tasks.delete(user_id, task_id)

    async def get_task(self, user_id: ObjectId, task_id: ObjectId) -> Task | None:
        return await self._tasks.get(user_id, task_id)

    async def list_tasks(self, user_id: ObjectId, *, status: str = "open", priority: str | None = None,
                         limit: int = 20) -> tuple[list[Task], int]:
        return await self._tasks.find_many(user_id, status=None if status == "all" else status, priority=priority, limit=limit)

    async def upcoming(self, user_id: ObjectId, days: int = 7) -> tuple[list[Task], list[Task]]:
        """(due within `days`, overdue). Both are open tasks only."""
        now = utcnow()
        upcoming = await self._tasks.due_between(user_id, before=now + timedelta(days=days), after=now)
        overdue = await self._tasks.due_between(user_id, before=now, after=None)
        return upcoming, overdue

    async def create_plan(self, user_id: ObjectId, tz: str, data: PlanCreateIn) -> list[Task]:
        """A day plan puts every item on the start date; a week plan on the last day of that 7-day window.
        Items are plain tasks tagged with the plan title, so they can be completed or edited individually."""
        zone = get_zone(tz)
        start = data.start_date or utcnow().astimezone(zone).date().isoformat()
        start_utc, _ = parse_when(start, zone, date_only_time=time(0, 0))
        due_day = start_utc.astimezone(zone).date() + timedelta(days=6 if data.period == "week" else 0)
        due = parse_when(due_day.isoformat(), zone)
        return [await self.create_task(user_id, tz, TaskCreateIn(title=item), plan=data.title, due_override=due)
                for item in data.items]

    # ------------------------------------------------------------------ reminders
    async def create_reminder(self, user_id: ObjectId, tz: str, data: ReminderCreateIn) -> Reminder:
        fields = self._reminder_fields(tz, data)
        return await self._reminders.create(user_id, fields)

    async def update_reminder(self, user_id: ObjectId, tz: str, ref: str, patch: ReminderPatch) -> Reminder:
        existing = await self._resolve_reminder(user_id, ref, ["active"])
        return await self.update_reminder_by_id(user_id, tz, existing, patch)

    async def update_reminder_by_id(self, user_id: ObjectId, tz: str, existing: Reminder, patch: ReminderPatch) -> Reminder:
        merged = {"message": existing.message, "frequency": existing.frequency, "at_time": existing.at_time,
                  "day": (WEEKDAY_FOR[existing.weekday] if existing.frequency == "weekly" and existing.weekday is not None
                          else str(existing.day_of_month) if existing.day_of_month else None),
                  "remind_at": existing.next_run_at.isoformat() if existing.frequency == "once" and existing.next_run_at else None}
        merged.update(patch.model_dump(exclude_none=True))
        if patch.frequency and patch.frequency != existing.frequency:
            merged.setdefault("remind_at", None)
        try:
            data = ReminderCreateIn(**merged)
        except ValueError as exc:
            raise ToolValidationError("That change doesn't make a valid reminder: " + _first_message(exc)) from exc
        updated = await self._reminders.update(user_id, existing.id, self._reminder_fields(tz, data), "updated")
        assert updated is not None
        return updated

    async def cancel_reminder(self, user_id: ObjectId, ref: str) -> Reminder:
        reminder = await self._resolve_reminder(user_id, ref, ["active", "cancelled"])
        if reminder.status == "cancelled":
            return reminder  # idempotent
        cancelled = await self._reminders.update(user_id, reminder.id, {"status": "cancelled", "next_run_at": None}, "cancelled")
        assert cancelled is not None
        return cancelled

    async def delete_reminder_by_id(self, user_id: ObjectId, reminder_id: ObjectId) -> bool:
        return await self._reminders.delete(user_id, reminder_id)

    async def get_reminder(self, user_id: ObjectId, reminder_id: ObjectId) -> Reminder | None:
        return await self._reminders.get(user_id, reminder_id)

    async def list_reminders(self, user_id: ObjectId, *, status: str = "active", limit: int = 20) -> tuple[list[Reminder], int]:
        return await self._reminders.find_many(user_id, status=None if status == "all" else status, limit=limit)

    # ------------------------------------------------------------------ internals
    def _reminder_fields(self, tz: str, data: ReminderCreateIn) -> dict[str, Any]:
        zone, now = get_zone(tz), utcnow()
        base: dict[str, Any] = {"message": " ".join(data.message.split()), "frequency": data.frequency, "timezone": tz,
                                "status": "active", "at_time": None, "weekday": None, "day_of_month": None,
                                "time_defaulted": False}
        if data.frequency == "once":
            when, _ = parse_when(data.remind_at or "", zone, date_only_time=time(9, 0))
            if when <= now:
                raise ToolValidationError("That time has already passed. Please give a future date and time.")
            return {**base, "next_run_at": when}
        at = data.at_time or DEFAULT_REMINDER_TIME
        rule = Rule(data.frequency, parse_clock(at),
                    parse_weekday(data.day) if data.frequency == "weekly" and data.day else None,
                    int(data.day) if data.frequency == "monthly" and data.day else None)
        return {**base, "at_time": f"{rule.at_time:%H:%M}", "weekday": rule.weekday, "day_of_month": rule.day_of_month,
                "time_defaulted": data.at_time is None, "next_run_at": next_occurrence(rule, zone, now)}

    async def _resolve_task(self, user_id: ObjectId, ref: str, statuses: list[str]) -> Task:
        if is_object_id(ref):
            found = await self._tasks.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found and found.status in statuses else [], ref, "task", lambda t: t.title)
        return choose_one(await self._tasks.find_by_title(user_id, ref, statuses=statuses), ref, "task", lambda t: t.title)

    async def _resolve_reminder(self, user_id: ObjectId, ref: str, statuses: list[str]) -> Reminder:
        if is_object_id(ref):
            found = await self._reminders.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found and found.status in statuses else [], ref, "reminder", lambda r: r.message)
        return choose_one(await self._reminders.find_by_message(user_id, ref, statuses=statuses), ref, "reminder",
                          lambda r: r.message)


WEEKDAY_FOR = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _first_message(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        return str(first["msg"]).removeprefix("Value error, ")
    return str(exc)

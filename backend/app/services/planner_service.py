"""Planner business logic: tasks, plans and reminders. Used by both the planner tools and the REST API."""
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta, timezone
from typing import Any

from bson import ObjectId

from app.core.errors import ToolValidationError
from app.models.planner import Reminder, Task
from app.repositories.planner_repository import ReminderRepository, TaskRepository
from app.schemas.planner import (PlanCreateIn, ReminderCreateIn, ReminderPatch, TaskCreateIn, TaskPatch)
from app.services.refs import split_choice, choose_one, is_object_id
from app.utils.recurrence import Rule, get_zone, next_occurrence, parse_clock, parse_weekday, parse_when
from app.utils.time import utcnow

# The reminder scheduler (app/services/reminder_scheduler.py) delivers reminders as notifications; the app sets this to True when it starts the
# scheduler. While it is False (delivery switched off), the notice below is shown so a saved reminder is never presented as an active alert.
REMINDER_DELIVERY_ACTIVE = False
DELIVERY_NOTICE = "Notifications are not active yet: it is saved in your reminders list but will not alert you."
DEFAULT_REMINDER_TIME = "09:00"


class PlannerService:
    def __init__(self, tasks: TaskRepository, reminders: ReminderRepository, day_plans: Any = None, llm: Any = None) -> None:
        self._tasks = tasks
        self._reminders = reminders
        self._plans = day_plans  # OwnedRepository over db.day_plans
        self._llm = llm  # for "break this task into steps"
        # Set by the container when Google Calendar sync exists: called after a reminder is created / changed / cancelled / deleted.
        self.on_reminder_change: Callable[[ObjectId, Reminder, str], Awaitable[None]] | None = None
        # Set by the container: Google Calendar (meetings are busy time when planning a day) and the users repository (working hours).
        self.calendar: Any = None
        self.users: Any = None

    async def _changed(self, user_id: ObjectId, reminder: Reminder, action: str) -> None:
        if self.on_reminder_change is None:
            return
        try:
            await self.on_reminder_change(user_id, reminder, action)
        except Exception:  # noqa: BLE001  syncing is a side effect: the reminder itself is already saved
            logging.getLogger("lifeos.reminders").exception("reminder change hook failed")

    # ------------------------------------------------------------------ tasks
    async def create_task(self, user_id: ObjectId, tz: str, data: TaskCreateIn, *, plan: str | None = None,
                          due_override: tuple[datetime, bool] | None = None) -> Task:
        due_at, date_only = due_override or (parse_when(data.due_date, get_zone(tz)) if data.due_date else (None, False))
        return await self._tasks.create(user_id, {
            "title": data.title, "description": data.description, "priority": data.priority, "due_at": due_at,
            "due_date_only": date_only, "plan": plan, "estimate_minutes": data.estimate_minutes,
            "list_name": " ".join(data.list_name.split()) if data.list_name else None,
            "subtasks": [_step(t) for t in data.subtasks], "scheduled_start": None, "scheduled_end": None})

    async def update_task(self, user_id: ObjectId, tz: str, ref: str, patch: TaskPatch) -> Task:
        task = await self._resolve_task(user_id, ref, ["open", "done"])
        return await self.update_task_by_id(user_id, tz, task.id, patch)

    async def update_task_by_id(self, user_id: ObjectId, tz: str, task_id: ObjectId, patch: TaskPatch) -> Task:
        changes: dict[str, Any] = {k: v for k, v in patch.model_dump(exclude_none=True).items() if k not in ("due_date", "clear_due")}
        for field in ("description", "estimate_minutes", "list_name"):  # explicitly sent as null: clear it
            if field in patch.model_fields_set and getattr(patch, field) is None:
                changes[field] = None
        if "title" in changes:
            changes["title"] = " ".join(changes["title"].split())
        if changes.get("list_name"):
            changes["list_name"] = " ".join(changes["list_name"].split()) or None
        if patch.due_date is not None:
            changes["due_at"], changes["due_date_only"] = parse_when(patch.due_date, get_zone(tz))
        elif patch.clear_due:
            changes["due_at"], changes["due_date_only"] = None, False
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
                         limit: int = 20, list_name: str | None = None, text: str | None = None) -> tuple[list[Task], int]:
        return await self._tasks.find_many(user_id, status=None if status == "all" else status, priority=priority, limit=limit,
                                           list_name=list_name, text=text)

    async def task_lists(self, user_id: ObjectId) -> list[str]:
        return await self._tasks.lists(user_id)

    async def reopen_task(self, user_id: ObjectId, ref: str) -> Task:
        task = await self._resolve_task(user_id, ref, ["done", "open"])
        if task.status == "open":
            return task
        reopened = await self._tasks.update(user_id, task.id, {"status": "open", "completed_at": None}, "reopened")
        assert reopened is not None
        return reopened

    async def complete_task_by_id(self, user_id: ObjectId, task_id: ObjectId, done: bool = True) -> Task | None:
        changes = {"status": "done", "completed_at": utcnow()} if done else {"status": "open", "completed_at": None}
        return await self._tasks.update(user_id, task_id, changes, "completed" if done else "reopened")

    # ------------------------------------------------------------------ subtasks (a checklist inside a task)
    async def add_subtasks(self, user_id: ObjectId, task_id: ObjectId, titles: list[str]) -> Task:
        task = await self._need_task(user_id, task_id)
        steps = task.subtasks + [_step(t) for t in titles if t.strip()]
        if len(steps) > 30:
            raise ToolValidationError("A task can have at most 30 steps.")
        return await self._tasks.update(user_id, task_id, {"subtasks": steps}, "steps_added")  # type: ignore[return-value]

    async def update_subtask(self, user_id: ObjectId, task_id: ObjectId, step_id: str, *, title: str | None = None, done: bool | None = None) -> Task:
        task = await self._need_task(user_id, task_id)
        steps = [dict(s) for s in task.subtasks]
        hit = next((s for s in steps if s["id"] == step_id), None)
        if hit is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("That step was not found.")
        if title is not None:
            hit["title"] = " ".join(title.split())
        if done is not None:
            hit["done"] = done
        return await self._tasks.update(user_id, task_id, {"subtasks": steps}, "step_updated")  # type: ignore[return-value]

    async def delete_subtask(self, user_id: ObjectId, task_id: ObjectId, step_id: str) -> Task:
        task = await self._need_task(user_id, task_id)
        return await self._tasks.update(user_id, task_id, {"subtasks": [s for s in task.subtasks if s["id"] != step_id]}, "step_deleted")  # type: ignore[return-value]

    async def break_down(self, user_id: ObjectId, ref: str, steps: int = 5) -> Task:
        """The model proposes concrete steps; they are added to the task's checklist (existing steps are kept) and, when the task had no estimate,
        the steps' minutes become its estimate."""
        from langchain_core.messages import HumanMessage, SystemMessage
        from app.prompts.planner_prompts import BREAKDOWN_PROMPT
        from app.schemas.planner import BreakDownDraft
        task = await self._resolve_task(user_id, ref, ["open"])
        if self._llm is None:
            raise ToolValidationError("Breaking tasks into steps isn't available right now.")
        context = f"Task: {task.title}" + (f"\nNotes: {task.description}" if task.description else "") + (
            "\nExisting steps: " + "; ".join(s["title"] for s in task.subtasks) if task.subtasks else "")
        draft = await self._llm.structured(BreakDownDraft, [SystemMessage(content=BREAKDOWN_PROMPT.format(n=steps)),
                                                            HumanMessage(content=f"<task>\n{context}\n</task>")])
        new = [st for st in draft.steps if st.title.strip()][:steps]
        if not new:
            raise ToolValidationError("I couldn't come up with steps for that task. Try adding a short description.")
        changes: dict[str, Any] = {"subtasks": task.subtasks + [_step(st.title[:200]) for st in new]}
        total = sum(max(5, min(240, st.minutes)) for st in new if st.minutes)
        if not task.estimate_minutes and total:
            changes["estimate_minutes"] = min(600, total)
        updated = await self._tasks.update(user_id, task.id, changes, "broken_down")
        assert updated is not None
        return updated

    async def _need_task(self, user_id: ObjectId, task_id: ObjectId) -> Task:
        task = await self._tasks.get(user_id, task_id)
        if task is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("I couldn't find that task.")
        return task

    # ------------------------------------------------------------------ moving many tasks at once
    async def reschedule(self, user_id: ObjectId, tz: str, which: str, to_date: str) -> list[Task]:
        """Moves every overdue (or every due-today) open task to `to_date`, keeping each task's time of day when it had one."""
        zone = get_zone(tz)
        target = parse_when(to_date, zone)[0].astimezone(zone).date()
        today0 = datetime.combine(utcnow().astimezone(zone).date(), time(0, 0), zone)
        window = {"$lt": today0} if which == "overdue" else {"$gte": today0, "$lt": today0 + timedelta(days=1)}
        tasks = await self._tasks.query(user_id, {"status": "open", "due_at": window}, limit=200)
        moved = []
        for t in tasks:
            if t.due_date_only:
                due, only = parse_when(target.isoformat(), zone)
            else:
                local = t.due_at.astimezone(zone)
                due, only = datetime.combine(target, local.time().replace(second=0, microsecond=0), zone).astimezone(timezone.utc), False
            updated = await self._tasks.update(user_id, t.id, {"due_at": due, "due_date_only": only, "scheduled_start": None, "scheduled_end": None},
                                               "rescheduled")
            if updated:
                moved.append(updated)
        return moved

    # ------------------------------------------------------------------ plan a day (time-blocking)
    async def plan_day(self, user_id: ObjectId, tz: str, date: str | None = None, start_time: str | None = None, end_time: str | None = None) -> dict[str, Any]:
        """Fits open tasks into the free time of one day (see day_scheduler for the rules), gives each placed task its time block and saves the
        plan (re-planning the same day replaces it). Returns the saved plan document."""
        from app.services import day_scheduler as ds
        zone, now = get_zone(tz), utcnow()
        today = now.astimezone(zone).date()
        day = parse_when(date, zone)[0].astimezone(zone).date() if date else today
        if day < today:
            raise ToolValidationError("That day has already passed. Pick today or a later day.")
        if day > today + timedelta(days=60):
            raise ToolValidationError("Plan at most 60 days ahead.")
        prefs = await self._prefs(user_id)
        start_hm, end_hm = start_time or prefs[0], end_time or prefs[1]
        day0 = datetime.combine(day, time(0, 0), zone)
        w0, w1 = datetime.combine(day, parse_clock(start_hm), zone), datetime.combine(day, parse_clock(end_hm), zone)
        if w1 <= w0:
            raise ToolValidationError("The day has to end after it starts (check the start and end times).")
        notes: list[str] = []
        if day == today:
            w0 = max(w0, ds.round_up(now.astimezone(zone)))
            if w0 >= w1:
                notes.append(f"Your planning hours for today ({start_hm}-{end_hm}) are over, so nothing was scheduled. Plan tomorrow instead.")

        # busy time: calendar meetings, then tasks that already have their own time on this day
        busy: list[ds.Busy] = []
        calendar_checked = False
        if self.calendar is not None:
            try:
                listing = await self.calendar.events(user_id, day.isoformat(), (day + timedelta(days=1)).isoformat())
                calendar_checked = True
                for ev in listing.items:
                    if ev.all_day or not getattr(ev, "busy", True) or ev.status == "cancelled":
                        continue
                    busy.append(ds.Busy(datetime.fromisoformat(ev.start), datetime.fromisoformat(ev.end), ev.title, "event", ev.id))
            except Exception:  # noqa: BLE001  not connected, expired or unreachable: plan without it, and say so
                notes.append("Google Calendar wasn't checked (not connected or not reachable), so meetings may overlap the plan.")
        else:
            notes.append("Google Calendar isn't set up, so meetings weren't taken into account.")

        open_tasks = await self._tasks.query(user_id, {"status": "open"}, limit=300)
        candidates: list[ds.Candidate] = []
        day_end = day0 + timedelta(days=1)
        for t in open_tasks:
            due = t.due_at.astimezone(zone) if t.due_at else None
            if due and not t.due_date_only and day0 <= due < day_end:  # its own time on this day: fixed, not moved
                busy.append(ds.Busy(due, due + timedelta(minutes=t.estimate_minutes or ds.DEFAULT_MINUTES), t.title, "task", str(t.id)))
                continue
            overdue = bool(due and due < day0)
            due_by_day = bool(due and due < day_end)
            soon = bool(due and due < day0 + timedelta(days=3))
            if due and not (due_by_day or soon) and t.priority != "high":
                continue  # due later: it can wait
            candidates.append(ds.Candidate(str(t.id), t.title, t.estimate_minutes or ds.DEFAULT_MINUTES, t.priority,
                                           due, t.created_at, must=overdue or due_by_day or t.priority == "high"))
        result = ds.schedule(w0, w1, busy, candidates) if w0 < w1 else ds.Schedule(
            blocks=[ds.Slot("event" if b.kind == "event" else "fixed", b.start, b.end, b.title, b.ref) for b in busy],
            unscheduled=[(c, "no time is left today") for c in candidates if c.must])
        if not candidates and not notes:
            notes.append("You have no open tasks to plan. Add some tasks, then plan again.")
        if result.deferred:
            notes.append(f"{result.deferred} more task(s) without a near due date didn't fit and can wait.")
        if not any(b.kind == "task" for b in result.blocks) and candidates and w0 < w1 and not result.unscheduled:
            notes.append("Nothing could be placed in the free time left.")

        if day != today:  # "due today" reads wrong on a plan for another day
            for b in result.blocks:
                if b.reason == "due today":
                    b.reason = "due that day"
        # apply: placed tasks get their block; tasks planned on this day before but not now lose theirs
        placed = {b.ref: b for b in result.blocks if b.kind == "task"}
        for task_id, b in placed.items():
            await self._tasks.update(user_id, ObjectId(task_id), {"scheduled_start": b.start.astimezone(timezone.utc),
                                                                  "scheduled_end": b.end.astimezone(timezone.utc)}, "scheduled")
        for t in await self._tasks.query(user_id, {"scheduled_start": {"$gte": day0, "$lt": day_end}}, limit=300):
            if str(t.id) not in placed:
                await self._tasks.update(user_id, t.id, {"scheduled_start": None, "scheduled_end": None}, "unscheduled")

        doc = {"date": day.isoformat(), "timezone": tz, "window_start": w0, "window_end": max(w0, w1),
               "blocks": [{"kind": b.kind, "start": b.start, "end": b.end, "title": b.title, "task_id": b.ref if b.kind != "event" else None,
                           "reason": b.reason} for b in result.blocks],
               "unscheduled": [{"task_id": c.task_id, "title": c.title, "minutes": c.minutes, "reason": why} for c, why in result.unscheduled],
               "deferred": result.deferred, "free_minutes": result.free_minutes if w0 < w1 else 0, "notes": notes,
               "calendar_checked": calendar_checked}
        if self._plans is None:
            return {**doc, "created_at": now}
        await self._plans.delete_where(user_id, {"date": day.isoformat()})
        saved = await self._plans.insert(user_id, doc)
        return saved or {**doc, "created_at": now}

    async def get_day_plan(self, user_id: ObjectId, tz: str, date: str | None = None) -> dict[str, Any] | None:
        if self._plans is None:
            return None
        zone = get_zone(tz)
        day = parse_when(date, zone)[0].astimezone(zone).date() if date else utcnow().astimezone(zone).date()
        return await self._plans.find_one(user_id, {"date": day.isoformat()})

    async def _prefs(self, user_id: ObjectId) -> tuple[str, str]:
        if self.users is None:
            return "09:00", "18:00"
        user = await self.users.get_by_id(user_id)
        p = getattr(user, "preferences", None)
        return (getattr(p, "planner_day_start", None) or "09:00", getattr(p, "planner_day_end", None) or "18:00")

    # ------------------------------------------------------------------ overview
    async def overview(self, user_id: ObjectId, tz: str) -> dict[str, Any]:
        zone, now = get_zone(tz), utcnow()
        today = now.astimezone(zone).date()
        day0 = datetime.combine(today, time(0, 0), zone)
        week0 = day0 - timedelta(days=today.weekday())
        overdue = await self._tasks.query(user_id, {"status": "open", "due_at": {"$lt": now}}, limit=50)
        due_today = await self._tasks.query(user_id, {"status": "open", "due_at": {"$gte": now, "$lt": day0 + timedelta(days=1)}}, limit=50)
        high = await self._tasks.query(user_id, {"status": "open", "due_at": None, "priority": "high"}, limit=10)
        rank = {"high": 0, "medium": 1, "low": 2}
        focus = overdue + sorted(due_today, key=lambda t: (rank[t.priority], t.due_at)) + high
        reminders, _ = await self._reminders.find_many(user_id, status="active", limit=3)
        return {
            "date": today.isoformat(), "overdue": len(overdue), "due_today": len(due_today),
            "done_today": await self._tasks.count(user_id, {"status": "done", "completed_at": {"$gte": day0}}),
            "done_this_week": await self._tasks.count(user_id, {"status": "done", "completed_at": {"$gte": week0}}),
            "open_total": await self._tasks.count(user_id, {"status": "open"}),
            "focus": focus[:12], "next_reminders": reminders, "plan": await self.get_day_plan(user_id, tz)}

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
        first_day = start_utc.astimezone(zone).date()
        due_day = first_day + timedelta(days=6 if data.period == "week" else 0)
        due = parse_when(due_day.isoformat(), zone)
        out = []
        for item in data.items:
            at, title = _timed_item(item)
            item_due = (datetime.combine(first_day, at, zone), False) if at and data.period == "day" else due
            out.append(await self.create_task(user_id, tz, TaskCreateIn(title=title), plan=data.title, due_override=item_due))
        return out

    # ------------------------------------------------------------------ reminders
    async def create_reminder(self, user_id: ObjectId, tz: str, data: ReminderCreateIn) -> Reminder:
        fields = self._reminder_fields(tz, data)
        reminder = await self._reminders.create(user_id, fields)
        await self._changed(user_id, reminder, "created")
        return reminder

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
        await self._changed(user_id, updated, "updated")
        return updated

    async def cancel_reminder(self, user_id: ObjectId, ref: str) -> Reminder:
        reminder = await self._resolve_reminder(user_id, ref, ["active", "cancelled"])
        if reminder.status == "cancelled":
            return reminder  # idempotent
        cancelled = await self._reminders.update(user_id, reminder.id, {"status": "cancelled", "next_run_at": None}, "cancelled")
        assert cancelled is not None
        await self._changed(user_id, cancelled, "cancelled")
        return cancelled

    async def delete_reminder_by_id(self, user_id: ObjectId, reminder_id: ObjectId) -> bool:
        existing = await self._reminders.get(user_id, reminder_id)
        if existing is not None:
            await self._changed(user_id, existing, "deleted")
        return await self._reminders.delete(user_id, reminder_id)

    async def agenda(self, user_id: ObjectId, tz: str, start: datetime, end: datetime, *, skip_synced: bool = True) -> list[dict[str, Any]]:
        """Reminder occurrences and dated tasks between two UTC instants, for the calendar views. Recurring reminders are expanded (up to 100
        occurrences each). Reminders already mirrored into Google Calendar are left out (they show there), unless `skip_synced` is False."""
        zone = get_zone(tz)
        out: list[dict[str, Any]] = []
        reminders, _ = await self._reminders.find_many(user_id, status="active", limit=200)
        raw_synced = set()
        if skip_synced:
            for doc in await self._reminders._col.find({"user_id": user_id, "status": "active", "google_event": {"$ne": None}}).to_list(length=500):
                if doc.get("google_event"):
                    raw_synced.add(doc["_id"])
        for r in reminders:
            if r.id in raw_synced or r.next_run_at is None:
                continue
            if r.frequency == "once":
                times = [r.next_run_at] if start <= r.next_run_at < end else []
            else:
                rule = Rule(r.frequency, parse_clock(r.at_time or DEFAULT_REMINDER_TIME), r.weekday, r.day_of_month)
                times, cursor = [], max(start, r.next_run_at) - timedelta(seconds=1)
                while len(times) < 100:
                    nxt = next_occurrence(rule, zone, cursor)
                    if nxt is None or nxt >= end:
                        break
                    times.append(nxt)
                    cursor = nxt
            for t in times:
                out.append({"kind": "reminder", "id": str(r.id), "title": r.message, "start": t.astimezone(zone).isoformat(timespec="minutes"),
                            "end": (t + timedelta(minutes=15)).astimezone(zone).isoformat(timespec="minutes"), "all_day": False,
                            "status": r.status, "frequency": r.frequency, "priority": None})
        for task in await self._tasks.in_range(user_id, start=start, end=end):
            due = task.due_at.astimezone(zone)
            if task.due_date_only:
                out.append({"kind": "task", "id": str(task.id), "title": task.title, "start": due.date().isoformat(),
                            "end": (due.date() + timedelta(days=1)).isoformat(), "all_day": True, "status": task.status, "frequency": None, "priority": task.priority})
            else:
                out.append({"kind": "task", "id": str(task.id), "title": task.title, "start": due.isoformat(timespec="minutes"),
                            "end": (due + timedelta(minutes=30)).isoformat(timespec="minutes"), "all_day": False, "status": task.status,
                            "frequency": None, "priority": task.priority})
        out.sort(key=lambda x: x["start"])
        return out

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
        base, detail = split_choice(ref)  # a choice picked from an earlier "which one?" list
        matches = await self._tasks.find_by_title(user_id, base if detail else ref, statuses=statuses)
        if detail:
            matches = [t for t in matches if _task_detail(t).lower() == detail.lower() and t.title.strip().lower() == base.strip().lower()] or matches
        return choose_one(matches, base if detail else ref, "task", lambda t: t.title, _task_detail)

    async def _resolve_reminder(self, user_id: ObjectId, ref: str, statuses: list[str]) -> Reminder:
        if is_object_id(ref):
            found = await self._reminders.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found and found.status in statuses else [], ref, "reminder", lambda r: r.message)
        base, detail = split_choice(ref)
        matches = await self._reminders.find_by_message(user_id, base if detail else ref, statuses=statuses)
        if detail:
            matches = [r for r in matches if _reminder_detail(r).lower() == detail.lower()] or matches
        return choose_one(matches, base if detail else ref, "reminder", lambda r: r.message, _reminder_detail)


def _step(title: str) -> dict[str, Any]:
    import uuid
    return {"id": uuid.uuid4().hex[:10], "title": " ".join(str(title).split())[:200], "done": False}


_TIMED = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*[-–:]?\s+(.+)$", re.I)


def _timed_item(item: str) -> tuple[time | None, str]:
    """'07:00 Gym' / '7am Gym' / '13:30 - Lunch' -> (time, title); anything else -> (None, item)."""
    m = _TIMED.match(item)
    if not m:
        return None, item.strip()
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if not m.group(2) and not half:
        return None, item.strip()  # "3 things to buy": a bare number is not a time
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None, item.strip()
    return time(hour, minute), m.group(4).strip()


def _task_detail(t: Task) -> str:
    due = getattr(t, "due_at", None)
    return f"due {due:%a %d %b}" if due else "no due date"


def _reminder_detail(r: Reminder) -> str:
    nxt = getattr(r, "next_run_at", None)
    return f"next {nxt:%a %d %b %H:%M} UTC" if nxt else getattr(r, "frequency", "")


WEEKDAY_FOR = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _first_message(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        return str(first["msg"]).removeprefix("Value error, ")
    return str(exc)

"""Direct (non-chat) access to the user's tasks and reminders. Same schemas and service as the planner agent's tools."""
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import NotFoundError, ToolValidationError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.user import PreferencesUpdate, UserUpdate
from app.schemas import planner as s
from app.services import planner_service as ps
from app.utils.ids import parse_object_id
from app.utils.recurrence import get_zone
from app.utils.time import utcnow

router = APIRouter(tags=["planner"])


def _zone(user: User):
    return get_zone(user.preferences.timezone)


class TaskNotFound(NotFoundError):
    code, message = "task_not_found", "Task not found."


class ReminderNotFound(NotFoundError):
    code, message = "reminder_not_found", "Reminder not found."


# ---------------------------------------------------------------- tasks
@router.post("/tasks", response_model=s.TaskItem, status_code=201)
async def create_task(payload: s.TaskCreateIn, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> s.TaskItem:
    task = await container.planner_service.create_task(user.id, user.preferences.timezone, payload)
    return s.TaskItem.from_model(task, _zone(user), utcnow())


@router.get("/tasks", response_model=s.TaskListOut)
async def list_tasks(status: Literal["open", "done", "all"] = "open", priority: Literal["low", "medium", "high"] | None = None,
                     limit: int = Query(20, ge=1, le=200), list_name: str | None = Query(None, alias="list", max_length=60),
                     q: str | None = Query(None, max_length=100), user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> s.TaskListOut:
    tasks, total = await container.planner_service.list_tasks(user.id, status=status, priority=priority, limit=limit,
                                                              list_name=list_name or None, text=(q or "").strip() or None)
    return s.TaskListOut(items=[s.TaskItem.from_model(t, _zone(user), utcnow()) for t in tasks], total=total)


@router.patch("/tasks/{task_id}", response_model=s.TaskItem)
async def update_task(task_id: str, payload: s.TaskPatch, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> s.TaskItem:
    oid = parse_object_id(task_id)
    if not await container.planner_service.get_task(user.id, oid):
        raise TaskNotFound()
    task = await container.planner_service.update_task_by_id(user.id, user.preferences.timezone, oid, payload)
    return s.TaskItem.from_model(task, _zone(user), utcnow())


@router.post("/tasks/{task_id}/complete", response_model=s.TaskItem)
async def complete_task(task_id: str, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> s.TaskItem:
    oid = parse_object_id(task_id)
    if not await container.planner_service.get_task(user.id, oid):
        raise TaskNotFound()
    return s.TaskItem.from_model(await container.planner_service.complete_task(user.id, str(oid)), _zone(user), utcnow())


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: str, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> Response:
    if not await container.planner_service.delete_task_by_id(user.id, parse_object_id(task_id)):
        raise TaskNotFound()
    return Response(status_code=204)


@router.post("/tasks/{task_id}/reopen", response_model=s.TaskItem)
async def reopen_task(task_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.TaskItem:
    task = await container.planner_service.complete_task_by_id(user.id, parse_object_id(task_id), done=False)
    if task is None:
        raise TaskNotFound()
    return s.TaskItem.from_model(task, _zone(user), utcnow())


class ListsOut(BaseModel):
    items: list[str]


@router.get("/task-lists", response_model=ListsOut)
async def task_lists(user: User = Depends(current_user), container: Container = Depends(get_container)) -> ListsOut:
    return ListsOut(items=await container.planner_service.task_lists(user.id))


class StepsIn(BaseModel):
    titles: list[str]


@router.post("/tasks/{task_id}/subtasks", response_model=s.TaskItem, status_code=201)
async def add_subtasks(task_id: str, payload: s.SubtaskIn, user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> s.TaskItem:
    task = await container.planner_service.add_subtasks(user.id, parse_object_id(task_id), [payload.title])
    return s.TaskItem.from_model(task, _zone(user), utcnow())


@router.patch("/tasks/{task_id}/subtasks/{step_id}", response_model=s.TaskItem)
async def update_subtask(task_id: str, step_id: str, payload: s.SubtaskPatch, user: User = Depends(current_user),
                         container: Container = Depends(get_container)) -> s.TaskItem:
    task = await container.planner_service.update_subtask(user.id, parse_object_id(task_id), step_id[:40], title=payload.title, done=payload.done)
    return s.TaskItem.from_model(task, _zone(user), utcnow())


@router.delete("/tasks/{task_id}/subtasks/{step_id}", response_model=s.TaskItem)
async def delete_subtask(task_id: str, step_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.TaskItem:
    task = await container.planner_service.delete_subtask(user.id, parse_object_id(task_id), step_id[:40])
    return s.TaskItem.from_model(task, _zone(user), utcnow())


class BreakDownBody(BaseModel):
    steps: int = 5


@router.post("/tasks/{task_id}/break-down", response_model=s.TaskItem)
async def break_down(task_id: str, payload: BreakDownBody, user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> s.TaskItem:
    """AI-suggested checklist steps for one task (added to its existing steps)."""
    oid = parse_object_id(task_id)
    if not await container.planner_service.get_task(user.id, oid):
        raise TaskNotFound()
    steps = max(2, min(10, payload.steps))
    return s.TaskItem.from_model(await container.planner_service.break_down(user.id, str(oid), steps), _zone(user), utcnow())


@router.post("/tasks/reschedule", response_model=s.RescheduleOut)
async def reschedule(payload: s.RescheduleIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.RescheduleOut:
    moved = await container.planner_service.reschedule(user.id, user.preferences.timezone, payload.which, payload.to_date)
    return s.RescheduleOut(moved=[s.TaskItem.from_model(t, _zone(user), utcnow()) for t in moved], to=payload.to_date[:10])


# ---------------------------------------------------------------- day plan and overview
class DayPlanNotFound(NotFoundError):
    code, message = "day_plan_not_found", "There's no plan for that day yet."


@router.post("/planner/day-plan", response_model=s.DayPlanOut)
async def plan_day(payload: s.PlanDayIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.DayPlanOut:
    """Fits open tasks into the day's free time around calendar meetings and saves the plan (re-planning the same day replaces it)."""
    doc = await container.planner_service.plan_day(user.id, user.preferences.timezone, payload.date, payload.start_time, payload.end_time)
    return s.day_plan_out(doc, _zone(user))


@router.get("/planner/day-plan", response_model=s.DayPlanOut)
async def get_day_plan(date: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> s.DayPlanOut:
    doc = await container.planner_service.get_day_plan(user.id, user.preferences.timezone, date)
    if doc is None:
        raise DayPlanNotFound()
    return s.day_plan_out(doc, _zone(user))


@router.get("/planner/overview", response_model=s.OverviewOut)
async def overview(user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.OverviewOut:
    from app.tools.planner import overview_out
    return overview_out(await container.planner_service.overview(user.id, user.preferences.timezone), _zone(user), utcnow())


# ---------------------------------------------------------------- reminders
def _notice() -> str | None:
    return None if ps.REMINDER_DELIVERY_ACTIVE else ps.DELIVERY_NOTICE


@router.post("/reminders", response_model=s.ReminderItem, status_code=201)
async def create_reminder(payload: s.ReminderCreateIn, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> s.ReminderItem:
    reminder = await container.planner_service.create_reminder(user.id, user.preferences.timezone, payload)
    return s.ReminderItem.from_model(reminder, _zone(user), _notice())


@router.get("/reminders", response_model=s.ReminderListOut)
async def list_reminders(status: Literal["active", "cancelled", "all"] = "active", limit: int = Query(20, ge=1, le=50),
                         user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.ReminderListOut:
    items, total = await container.planner_service.list_reminders(user.id, status=status, limit=limit)
    return s.ReminderListOut(items=[s.ReminderItem.from_model(r, _zone(user)) for r in items], total=total)


@router.patch("/reminders/{reminder_id}", response_model=s.ReminderItem)
async def update_reminder(reminder_id: str, payload: s.ReminderPatch, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> s.ReminderItem:
    existing = await container.planner_service.get_reminder(user.id, parse_object_id(reminder_id))
    if existing is None or existing.status != "active":
        raise ReminderNotFound()
    updated = await container.planner_service.update_reminder_by_id(user.id, user.preferences.timezone, existing, payload)
    return s.ReminderItem.from_model(updated, _zone(user), _notice())


@router.post("/reminders/{reminder_id}/cancel", response_model=s.ReminderItem)
async def cancel_reminder(reminder_id: str, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> s.ReminderItem:
    oid = parse_object_id(reminder_id)
    if not await container.planner_service.get_reminder(user.id, oid):
        raise ReminderNotFound()
    return s.ReminderItem.from_model(await container.planner_service.cancel_reminder(user.id, str(oid)), _zone(user))


@router.delete("/reminders/{reminder_id}", status_code=204)
async def delete_reminder(reminder_id: str, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> Response:
    if not await container.planner_service.delete_reminder_by_id(user.id, parse_object_id(reminder_id)):
        raise ReminderNotFound()
    return Response(status_code=204)


# ---------------------------------------------------------------- calendar views and Google Calendar sync
class AgendaItem(BaseModel):
    kind: Literal["reminder", "task"]
    id: str
    title: str
    start: str
    end: str
    all_day: bool
    status: str
    frequency: str | None = None
    priority: str | None = None


class AgendaOut(BaseModel):
    items: list[AgendaItem]
    time_zone: str


class SyncIn(BaseModel):
    enabled: bool


class SyncOut(BaseModel):
    enabled: bool
    synced: int
    note: str | None = None


def _local_bound(value: str, zone) -> datetime:
    try:
        d = datetime.fromisoformat(value)
    except ValueError:
        raise ToolValidationError("Use dates such as 2026-12-01.") from None
    if d.tzinfo is None:
        d = datetime.combine(d.date(), datetime.min.time()) if "T" not in value else d
        d = d.replace(tzinfo=zone)
    return d.astimezone(timezone.utc)


@router.get("/planner/agenda", response_model=AgendaOut)
async def agenda(start: str = Query(..., max_length=40), end: str = Query(..., max_length=40), user: User = Depends(current_user),
                 container: Container = Depends(get_container)) -> AgendaOut:
    """Reminder occurrences and dated tasks in [start, end), in the user's timezone: what the Calendar page shows as "LifeOS reminders & tasks"."""
    zone = _zone(user)
    t0, t1 = _local_bound(start, zone), _local_bound(end, zone)
    if t1 <= t0 or (t1 - t0).days > 366:
        raise ToolValidationError("Pick a range of up to a year.")
    items = await container.planner_service.agenda(user.id, user.preferences.timezone, t0, t1)
    return AgendaOut(items=[AgendaItem(**i) for i in items], time_zone=user.preferences.timezone)


@router.post("/reminders/calendar-sync", response_model=SyncOut)
async def reminders_calendar_sync(body: SyncIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> SyncOut:
    """Turns "Add my reminders to Google Calendar" on (and adds every active reminder) or off (and removes the events LifeOS added)."""
    sync = container.reminder_sync
    await container.user_service.update_profile(user, UserUpdate(preferences=PreferencesUpdate(sync_reminders_to_calendar=body.enabled)))
    if body.enabled:
        if not await sync.enabled(user.id):
            return SyncOut(enabled=True, synced=0, note="Connect Google Calendar with permission to edit events, then reminders will be added there.")
        return SyncOut(enabled=True, synced=await sync.sync_all(user.id))
    return SyncOut(enabled=False, synced=await sync.unsync_all(user.id))

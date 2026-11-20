"""Direct (non-chat) access to the user's tasks and reminders. Same schemas and service as the planner agent's tools."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import NotFoundError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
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
                     limit: int = Query(20, ge=1, le=50), user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> s.TaskListOut:
    tasks, total = await container.planner_service.list_tasks(user.id, status=status, priority=priority, limit=limit)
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

"""Planner documents: tasks and reminders (all user-scoped; datetimes are stored in UTC)."""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId


class Task(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    title: str
    description: str | None = None
    status: Literal["open", "done"] = "open"
    priority: Literal["low", "medium", "high"] = "medium"
    due_at: datetime | None = None
    due_date_only: bool = False  # the user gave a date without a time (due at end of that local day)
    plan: str | None = None  # label of the plan this task was created from
    estimate_minutes: int | None = None  # how long the user expects it to take (planning uses 30 min when unknown)
    list_name: str | None = None  # a list / project the task belongs to, e.g. "Work"
    subtasks: list[dict[str, Any]] = Field(default_factory=list)  # [{"id", "title", "done"}] checklist steps
    scheduled_start: datetime | None = None  # time block given by "Plan my day" (UTC)
    scheduled_end: datetime | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)  # append-only change log


class Reminder(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    message: str
    frequency: Literal["once", "daily", "weekly", "monthly"]
    at_time: str | None = None  # "HH:MM" local wall-clock time for recurring reminders
    weekday: int | None = None  # 0 = Monday (weekly)
    day_of_month: int | None = None  # monthly
    timezone: str  # IANA zone the schedule is defined in
    next_run_at: datetime | None = None  # next occurrence in UTC; None once finished/cancelled
    status: Literal["active", "cancelled", "completed"] = "active"
    time_defaulted: bool = False  # recurring reminder created without an explicit time (09:00 assumed)
    created_at: datetime
    updated_at: datetime
    last_run_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)


class DayPlan(MongoModel):
    """The time-blocked plan for one local date (one per user and date; re-planning replaces it)."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    date: str  # YYYY-MM-DD in `timezone`
    timezone: str
    window_start: datetime
    window_end: datetime
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    unscheduled: list[dict[str, Any]] = Field(default_factory=list)
    deferred: int = 0
    free_minutes: int = 0
    notes: list[str] = Field(default_factory=list)
    calendar_checked: bool = False
    created_at: datetime
    updated_at: datetime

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

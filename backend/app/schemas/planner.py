"""Planner inputs/outputs shared by the tools (agent path) and the REST API (direct path)."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.planner import Reminder, Task
from app.utils.recurrence import (WEEKDAY_NAMES, parse_clock, parse_weekday, validate_when)

Priority = Literal["low", "medium", "high"]
Frequency = Literal["once", "daily", "weekly", "monthly"]


def _lower(value):
    return value.strip().lower() if isinstance(value, str) else value


def _split_items(value):
    if isinstance(value, str):
        return [part.strip() for part in value.replace("\r", "").replace("\n", ";").split(";") if part.strip()]
    return value


WhenStr = Annotated[str, AfterValidator(validate_when)]
LowerPriority = Annotated[Priority, BeforeValidator(_lower)]
LowerFrequency = Annotated[Frequency, BeforeValidator(_lower)]
Ref = Annotated[str, Field(min_length=1, max_length=200, description="Item id, or words from its title")]


def fmt_local(value: datetime | None, zone: ZoneInfo, *, date_only: bool = False) -> str | None:
    if value is None:
        return None
    local = value.astimezone(zone)
    return local.strftime("%a %d %b %Y") if date_only else local.strftime("%a %d %b %Y, %H:%M")


# ---------------------------------------------------------------- tasks
class TaskCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: WhenStr | None = Field(default=None, description="ISO-8601 date or date-time in the user's timezone")
    priority: LowerPriority = "medium"

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: WhenStr | None = None
    priority: LowerPriority | None = None

    @model_validator(mode="after")
    def _something_changes(self):
        if all(v is None for v in (self.title, self.description, self.due_date, self.priority)):
            raise ValueError("nothing to update")
        return self


class TaskUpdateIn(TaskPatch):
    task: Ref


class TaskRefIn(BaseModel):
    task: Ref


class TaskListIn(BaseModel):
    status: Annotated[Literal["open", "done", "all"], BeforeValidator(_lower)] = "open"
    priority: LowerPriority | None = None
    limit: int = Field(default=20, ge=1, le=50)


class UpcomingIn(BaseModel):
    days: int = Field(default=7, ge=1, le=60)


class PlanCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    period: Annotated[Literal["day", "week"], BeforeValidator(_lower)] = "day"
    start_date: WhenStr | None = None
    items: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], BeforeValidator(_split_items),
                     Field(min_length=1, max_length=20, description="Plan items separated by ';' or new lines")]


class TaskItem(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: Literal["open", "done"]
    priority: Priority
    due: str | None = None  # display string in the user's timezone
    due_at: datetime | None = None
    overdue: bool = False
    plan: str | None = None

    @classmethod
    def from_model(cls, task: Task, zone: ZoneInfo, now: datetime | None = None) -> "TaskItem":
        now = now or datetime.now(timezone.utc)
        return cls(id=str(task.id), title=task.title, description=task.description, status=task.status,
                   priority=task.priority, due=fmt_local(task.due_at, zone, date_only=task.due_date_only),
                   due_at=task.due_at, plan=task.plan,
                   overdue=bool(task.status == "open" and task.due_at and task.due_at < now))


class TaskListOut(BaseModel):
    items: list[TaskItem]
    total: int


class UpcomingOut(BaseModel):
    upcoming: list[TaskItem]
    overdue: list[TaskItem]


class PlanOut(BaseModel):
    title: str
    created: list[TaskItem]


class DeletedOut(BaseModel):
    id: str
    title: str


# ---------------------------------------------------------------- reminders
class ReminderCreateIn(BaseModel):
    message: str = Field(min_length=1, max_length=300)
    frequency: LowerFrequency = "once"
    remind_at: WhenStr | None = Field(default=None, description="ISO-8601 date-time (required for one-time reminders)")
    at_time: str | None = Field(default=None, description="HH:MM, 24-hour (recurring; 09:00 if omitted)")
    day: str | None = Field(default=None, max_length=20,
                            description="Weekday name for weekly reminders, day of month (1-31) for monthly")

    @model_validator(mode="after")
    def _consistent(self):
        if self.frequency == "once":
            if not self.remind_at:
                raise ValueError("a date and time is required for a one-time reminder (remind_at)")
            return self
        if self.at_time:
            parse_clock(self.at_time)
        if self.frequency == "weekly":
            if not self.day:
                raise ValueError("a weekday is required for a weekly reminder (day)")
            parse_weekday(self.day)
        if self.frequency == "monthly":
            if not self.day or not self.day.strip().isdigit() or not 1 <= int(self.day) <= 31:
                raise ValueError("a day of the month (1-31) is required for a monthly reminder (day)")
        return self


class ReminderPatch(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=300)
    frequency: LowerFrequency | None = None
    remind_at: WhenStr | None = None
    at_time: str | None = None
    day: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _something_changes(self):
        if all(v is None for v in (self.message, self.frequency, self.remind_at, self.at_time, self.day)):
            raise ValueError("nothing to update")
        return self


class ReminderUpdateIn(ReminderPatch):
    reminder: Ref


class ReminderRefIn(BaseModel):
    reminder: Ref


class ReminderListIn(BaseModel):
    status: Annotated[Literal["active", "cancelled", "all"], BeforeValidator(_lower)] = "active"
    limit: int = Field(default=20, ge=1, le=50)


class ReminderItem(BaseModel):
    id: str
    message: str
    frequency: Frequency
    schedule: str
    next_run: str | None = None
    next_run_at: datetime | None = None
    status: Literal["active", "cancelled", "completed"]
    notice: str | None = None  # honest caveats, e.g. time defaulted / delivery not active

    @classmethod
    def from_model(cls, r: Reminder, zone: ZoneInfo, notice: str | None = None) -> "ReminderItem":
        at = r.at_time or ""
        schedule = {"once": f"{fmt_local(r.next_run_at, zone) or 'one time'} ({r.timezone})",
                    "daily": f"Every day at {at} ({r.timezone})",
                    "weekly": f"Every {WEEKDAY_NAMES[r.weekday or 0]} at {at} ({r.timezone})",
                    "monthly": f"On day {r.day_of_month} of every month at {at} ({r.timezone})"}[r.frequency]
        notes = [n for n in (("No time was given, so 09:00 was assumed." if r.time_defaulted else None), notice) if n]
        return cls(id=str(r.id), message=r.message, frequency=r.frequency, schedule=schedule,
                   next_run=fmt_local(r.next_run_at, zone), next_run_at=r.next_run_at, status=r.status,
                   notice=" ".join(notes) or None)


class ReminderListOut(BaseModel):
    items: list[ReminderItem]
    total: int

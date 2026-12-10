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


def _blank_none(value):
    return None if isinstance(value, str) and not value.strip() else value


def _minutes(value):
    """'45', '45 min', '1h', '1.5 hours', '1h 30m' -> minutes (the planner sends text)."""
    if isinstance(value, str):
        text = value.strip().lower()
        if not text:
            return None
        if text.isdigit():
            return int(text)
        import re
        h = re.search(r"(\d+(?:\.\d+)?)\s*h", text)
        m = re.search(r"(\d+)\s*m", text)
        if h or m:
            return round(float(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)
    return value


Minutes = Annotated[Annotated[int, Field(ge=5, le=600)] | None, BeforeValidator(_minutes)]
ListName = Annotated[Annotated[str, Field(max_length=60)] | None, BeforeValidator(_blank_none)]
Steps = Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], BeforeValidator(_split_items), Field(max_length=20)]


# ---------------------------------------------------------------- tasks
class TaskCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: WhenStr | None = Field(default=None, description="ISO-8601 date or date-time in the user's timezone")
    priority: LowerPriority = "medium"
    estimate_minutes: Minutes = Field(default=None, description="How long it takes, in minutes, only if the user said")
    list_name: ListName = Field(default=None, description="A list or project the user named, e.g. Work, Home")
    subtasks: Steps = Field(default_factory=list, description="Checklist steps the user listed, separated by ';'")

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    due_date: WhenStr | None = None
    clear_due: bool = Field(default=False, description="True to remove the due date")
    priority: LowerPriority | None = None
    estimate_minutes: Minutes = None
    list_name: ListName = None

    @model_validator(mode="after")
    def _something_changes(self):
        # description / estimate / list sent as null mean "clear it"; title, due date and priority can't be cleared that way
        clearable = {"description", "estimate_minutes", "list_name"} & self.model_fields_set
        if all(v is None for v in (self.title, self.due_date, self.priority)) and not clearable and not self.clear_due:
            raise ValueError("nothing to update")
        return self


class SubtaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SubtaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    done: bool | None = None


class SubtaskOut(BaseModel):
    id: str
    title: str
    done: bool = False


class TaskUpdateIn(TaskPatch):
    task: Ref


class TaskRefIn(BaseModel):
    task: Ref


class TaskListIn(BaseModel):
    status: Annotated[Literal["open", "done", "all"], BeforeValidator(_lower)] = "open"
    priority: LowerPriority | None = None
    list_name: ListName = Field(default=None, description="Only tasks in this list")
    limit: int = Field(default=20, ge=1, le=50)


class UpcomingIn(BaseModel):
    days: int = Field(default=7, ge=1, le=60)


class PlanCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    period: Annotated[Literal["day", "week"], BeforeValidator(_lower)] = "day"
    start_date: WhenStr | None = Field(default=None, description="The day the plan is for (ISO date from the DATES table). REQUIRED whenever the "
                                                                 "user names a day (tomorrow, Saturday, ...); omit only for today")
    items: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], BeforeValidator(_split_items),
                     Field(min_length=1, max_length=20, description="Plan items separated by ';'. Start an item with its 24-hour time "
                                                                   "when the user gave one: '07:00 Gym; 09:00 Deep work until 12; Errands'")]


class TaskItem(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: Literal["open", "done"]
    priority: Priority
    due: str | None = None  # display string in the user's timezone
    due_at: datetime | None = None
    due_date_only: bool = False
    overdue: bool = False
    plan: str | None = None
    estimate_minutes: int | None = None
    list_name: str | None = None
    subtasks: list[SubtaskOut] = []
    scheduled: str | None = None  # "Tue 01 Dec, 09:00-09:30" when "Plan my day" gave it a time block
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None

    @classmethod
    def from_model(cls, task: Task, zone: ZoneInfo, now: datetime | None = None) -> "TaskItem":
        now = now or datetime.now(timezone.utc)
        scheduled = None
        if task.scheduled_start and task.scheduled_end:
            s, e = task.scheduled_start.astimezone(zone), task.scheduled_end.astimezone(zone)
            scheduled = f"{s:%a %d %b}, {s:%H:%M}-{e:%H:%M}"
        return cls(id=str(task.id), title=task.title, description=task.description, status=task.status,
                   priority=task.priority, due=fmt_local(task.due_at, zone, date_only=task.due_date_only),
                   due_at=task.due_at, due_date_only=task.due_date_only, plan=task.plan,
                   overdue=bool(task.status == "open" and task.due_at and task.due_at < now),
                   estimate_minutes=task.estimate_minutes, list_name=task.list_name,
                   subtasks=[SubtaskOut(**st) for st in task.subtasks], scheduled=scheduled,
                   scheduled_start=task.scheduled_start, scheduled_end=task.scheduled_end,
                   completed_at=task.completed_at, created_at=task.created_at)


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


# ---------------------------------------------------------------- day plan, rescheduling, breakdown, overview
def _hhmm(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return f"{parse_clock(value):%H:%M}"


Clock = Annotated[str | None, BeforeValidator(_hhmm)]


class PlanDayIn(BaseModel):
    date: WhenStr | None = Field(default=None, description="The day to plan (ISO date); today if omitted")
    start_time: Clock = Field(default=None, description="HH:MM the planned day starts, only if the user said (default: their working hours)")
    end_time: Clock = Field(default=None, description="HH:MM the planned day ends, only if the user said")


class DayPlanRefIn(BaseModel):
    date: WhenStr | None = Field(default=None, description="ISO date; today if omitted")


class PlanBlockOut(BaseModel):
    kind: Literal["task", "event", "fixed"]  # task = placed by the planner; event = calendar meeting; fixed = task with its own time
    start: datetime
    end: datetime
    time: str  # "09:00-09:30" local
    title: str
    task_id: str | None = None
    reason: str | None = None


class UnscheduledOut(BaseModel):
    task_id: str
    title: str
    minutes: int
    reason: str


class DayPlanOut(BaseModel):
    date: str
    day_label: str
    window: str  # "09:00-18:00"
    blocks: list[PlanBlockOut]
    unscheduled: list[UnscheduledOut] = []
    deferred: int = 0
    planned_minutes: int = 0
    free_minutes: int = 0
    calendar_checked: bool = False
    notes: list[str] = []
    created_at: datetime | None = None


class RescheduleIn(BaseModel):
    which: Annotated[Literal["overdue", "today"], BeforeValidator(_lower)] = Field(
        default="overdue", description="overdue = every open task whose due date has passed; today = every open task due today")
    to_date: WhenStr = Field(description="The new due date (ISO date)")


class RescheduleOut(BaseModel):
    moved: list[TaskItem]
    to: str


class BreakDownIn(BaseModel):
    task: Ref
    steps: int = Field(default=5, ge=2, le=10, description="How many steps, only if the user said")


class StepDraft(BaseModel):
    title: str = Field(max_length=200)
    minutes: int | None = None


class BreakDownDraft(BaseModel):
    """What the model proposes: concrete, ordered steps (untrusted: validated and clipped)."""
    steps: list[StepDraft]

    @field_validator("steps", mode="before")
    @classmethod
    def _clip(cls, v):
        return v[:10] if isinstance(v, list) else v


class OverviewIn(BaseModel):
    pass


class OverviewOut(BaseModel):
    date: str
    day_label: str
    overdue: int
    due_today: int
    done_today: int
    done_this_week: int
    open_total: int
    focus: list[TaskItem]  # overdue + due today, most important first
    next_reminders: list["ReminderItem"] = []
    plan: DayPlanOut | None = None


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


OverviewOut.model_rebuild()


def day_plan_out(doc: dict, zone: ZoneInfo) -> DayPlanOut:
    """A saved day plan (see PlannerService.plan_day) in the user's timezone."""
    from datetime import date as _date

    def hm(v: datetime) -> str:
        return v.astimezone(zone).strftime("%H:%M")
    blocks = [PlanBlockOut(kind=b["kind"], start=b["start"], end=b["end"], time=f"{hm(b['start'])}-{hm(b['end'])}", title=b["title"],
                           task_id=b.get("task_id"), reason=b.get("reason")) for b in doc.get("blocks", [])]
    planned = sum(int((b.end - b.start).total_seconds() // 60) for b in blocks if b.kind == "task")
    day = _date.fromisoformat(doc["date"])
    return DayPlanOut(date=doc["date"], day_label=day.strftime("%A %d %B %Y"), window=f"{hm(doc['window_start'])}-{hm(doc['window_end'])}",
                      blocks=blocks, unscheduled=[UnscheduledOut(**u) for u in doc.get("unscheduled", [])], deferred=doc.get("deferred", 0),
                      planned_minutes=planned, free_minutes=doc.get("free_minutes", 0), calendar_checked=doc.get("calendar_checked", False),
                      notes=doc.get("notes", []), created_at=doc.get("created_at"))


def plan_text(o: DayPlanOut) -> str:
    """Chat reply for a day plan: the timeline, then what didn't fit, then notes."""
    lines = [f"Plan for {o.day_label} ({o.window}):"]
    for b in o.blocks:
        tag = {"task": "", "event": " (meeting)", "fixed": " (fixed time)"}[b.kind]
        why = f" - {b.reason}" if b.kind == "task" and b.reason else ""
        lines.append(f"  {b.time}  {b.title}{tag}{why}")
    if not o.blocks:
        lines.append("  Nothing scheduled.")
    if o.unscheduled:
        lines += ["", "Didn't fit:"] + [f"  - {u.title} ({u.minutes} min): {u.reason}" for u in o.unscheduled]
    hours = f"{o.planned_minutes // 60}h {o.planned_minutes % 60:02d}m" if o.planned_minutes >= 60 else f"{o.planned_minutes} min"
    lines += ["", f"{hours} of tasks planned, {o.free_minutes} min left free."] + o.notes
    return "\n".join(lines)

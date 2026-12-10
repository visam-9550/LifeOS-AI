"""Calendar API and tool schemas. Times going IN are local wall-clock in the user's timezone (an explicit offset is also accepted); times coming
OUT are ISO-8601 with an offset (timed events) or plain dates (all-day events, end exclusive as in Google Calendar)."""
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.utils.recurrence import validate_when

EMAIL = re.compile(r"^[^@\s<>]{1,64}@[^@\s<>]{1,190}\.[A-Za-z]{2,24}$")
MAX_REMINDER_MINUTES = 40320  # Google's limit: 4 weeks


def _blank_to_none(v: Any) -> Any:
    return None if isinstance(v, str) and not v.strip() else v


def _split_list(v: Any) -> Any:
    """Models and forms send attendees/reminders as a list or as one comma-separated string."""
    if isinstance(v, str):
        return [p.strip() for p in re.split(r"[,;\n]", v) if p.strip()]
    return v


Opt = Annotated[str | None, BeforeValidator(_blank_to_none)]
When = Annotated[str, BeforeValidator(lambda v: v.strip() if isinstance(v, str) else v)]


def _check_when(v: str | None) -> str | None:
    return validate_when(v) if v is not None else None


def _emails(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out: list[str] = []
    for raw in v:
        e = raw.strip().strip("<>").lower()
        if not EMAIL.match(e):
            raise ValueError(f"'{raw[:60]}' is not a valid email address")
        if e not in out:
            out.append(e)
    if len(out) > 50:
        raise ValueError("at most 50 guests")
    return out


def _reminders(v: list[int] | None) -> list[int] | None:
    if v is None:
        return None
    out = sorted({int(m) for m in v})
    if any(m < 0 or m > MAX_REMINDER_MINUTES for m in out):
        raise ValueError("reminders must be between 0 minutes and 4 weeks before the event")
    if len(out) > 5:
        raise ValueError("at most 5 reminders")
    return out


# ---------------------------------------------------------------- outputs
class CalendarOut(BaseModel):
    id: str
    name: str
    primary: bool
    color: str
    access_role: str
    writable: bool
    time_zone: str | None = None
    selected: bool = True


class AttendeeOut(BaseModel):
    email: str
    name: str | None = None
    response: str
    organizer: bool = False
    is_self: bool = False
    optional: bool = False


class EventOut(BaseModel):
    id: str
    calendar_id: str
    calendar_name: str | None = None
    title: str
    description: str | None = None
    location: str | None = None
    all_day: bool
    start: str  # ISO date-time with offset (user's zone) or YYYY-MM-DD
    end: str
    status: str
    attendees: list[AttendeeOut] = []
    organizer: str | None = None
    organizer_self: bool = True
    html_link: str | None = None
    meet_link: str | None = None
    reminders_default: bool = True
    reminders: list[int] = []
    recurring: bool = False
    color: str
    busy: bool = True
    editable: bool = False
    when: str  # human-readable, in the user's zone


class EventListOut(BaseModel):
    items: list[EventOut]
    start: str
    end: str
    time_zone: str
    calendars: list[CalendarOut] = []
    truncated: bool = False


class CalendarStatusOut(BaseModel):
    configured: bool
    connected: bool
    account: str | None = None
    access: Literal["none", "read", "read_write"] = "none"
    needs_reauth: bool = False
    google_accounts: list[str] = []  # connected Google accounts Calendar could be added to
    time_zone: str = "UTC"


class AuthorizeOut(BaseModel):
    authorization_url: str


class BusySlot(BaseModel):
    start: str
    end: str


class AvailabilityOut(BaseModel):
    start: str
    end: str
    time_zone: str
    busy: list[BusySlot]
    free: list[BusySlot]  # free windows of at least `duration_minutes` within working hours
    requested_slot_free: bool | None = None
    conflicts: list[str] = []  # titles of events that overlap the requested slot (when known)


class DeletedEventOut(BaseModel):
    id: str
    title: str
    when: str
    notified: bool


# ---------------------------------------------------------------- inputs (REST + tools share them)
class EventCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    start: When = Field(description="ISO-8601 date-time in the user's timezone, e.g. 2026-11-30T15:00 (a bare date for an all-day event)")
    end: Annotated[str | None, BeforeValidator(_blank_to_none)] = Field(default=None, description="ISO-8601 end; omit to use duration_minutes")
    duration_minutes: int | None = Field(default=None, ge=5, le=24 * 60 * 14, description="Length when no end is given (default 60)")
    all_day: bool = False
    location: Opt = Field(default=None, max_length=500)
    description: Opt = Field(default=None, max_length=5000)
    attendees: Annotated[list[str] | None, BeforeValidator(_split_list)] = Field(default=None, description="Guest email addresses")
    reminders: Annotated[list[int] | None, BeforeValidator(_split_list)] = Field(default=None, description="Minutes before the event for each reminder")
    add_meet: bool = Field(default=False, description="Add a Google Meet video link")
    repeat: Annotated[Literal["none", "daily", "weekdays", "weekly", "monthly", "yearly"], BeforeValidator(lambda v: (v or "none").strip().lower() if isinstance(v, str) else v)] = Field(
        default="none", description="Make it a repeating event: daily, weekdays, weekly (same weekday as the start), monthly or yearly")
    repeat_until: Annotated[str | None, BeforeValidator(_blank_to_none)] = Field(default=None, description="Last date of a repeating event (YYYY-MM-DD); omit = no end")
    repeat_count: int | None = Field(default=None, ge=1, le=500, description="Number of occurrences of a repeating event; omit = no end")
    notify_attendees: bool = Field(default=True, description="Email the guests an invitation")
    calendar: Opt = Field(default=None, max_length=300, description="Calendar id or name; default is the primary calendar")

    @field_validator("start", "end")
    @classmethod
    def _when(cls, v: str | None) -> str | None:
        return _check_when(v)

    @field_validator("attendees")
    @classmethod
    def _guests(cls, v: list[str] | None) -> list[str] | None:
        return _emails(v)

    @field_validator("reminders")
    @classmethod
    def _rem(cls, v: list[int] | None) -> list[int] | None:
        return _reminders(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("a title is required")
        return v

    @model_validator(mode="after")
    def _all_day_from_bare_date(self) -> "EventCreateIn":
        if "T" not in self.start and " " not in self.start:
            self.all_day = True
        return self


class EventUpdateIn(BaseModel):
    title: Annotated[str | None, BeforeValidator(_blank_to_none)] = Field(default=None, max_length=300)
    start: Annotated[str | None, BeforeValidator(_blank_to_none)] = None
    start_time: Annotated[str | None, BeforeValidator(_blank_to_none)] = Field(default=None, description="HH:MM: a new time on the event's own day")
    end: Annotated[str | None, BeforeValidator(_blank_to_none)] = None
    duration_minutes: int | None = Field(default=None, ge=5, le=24 * 60 * 14)
    all_day: bool | None = None
    location: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    attendees: Annotated[list[str] | None, BeforeValidator(_split_list)] = None
    reminders: Annotated[list[int] | None, BeforeValidator(_split_list)] = None
    add_meet: bool = False
    notify_attendees: bool = True

    @field_validator("start", "end")
    @classmethod
    def _when(cls, v: str | None) -> str | None:
        return _check_when(v)

    @field_validator("start_time")
    @classmethod
    def _clock(cls, v: str | None) -> str | None:
        if v is None:
            return v
        from app.utils.recurrence import parse_clock
        return f"{parse_clock(v):%H:%M}"

    @field_validator("attendees")
    @classmethod
    def _guests(cls, v: list[str] | None) -> list[str] | None:
        return _emails(v)

    @field_validator("reminders")
    @classmethod
    def _rem(cls, v: list[int] | None) -> list[int] | None:
        return _reminders(v)

    def changes_anything(self) -> bool:
        return any(v is not None for v in (self.title, self.start, self.start_time, self.end, self.duration_minutes, self.all_day, self.location, self.description,
                                           self.attendees, self.reminders)) or self.add_meet


class AvailabilityIn(BaseModel):
    start: When = Field(description="Window start: ISO date or date-time in the user's timezone")
    end: Annotated[str | None, BeforeValidator(_blank_to_none)] = Field(default=None, description="Window end; default: end of the start day")
    duration_minutes: int = Field(default=30, ge=5, le=24 * 60, description="Length of the slot being looked for")
    work_start: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    work_end: str = Field(default="18:00", pattern=r"^\d{2}:\d{2}$")

    @field_validator("start", "end")
    @classmethod
    def _when(cls, v: str | None) -> str | None:
        return _check_when(v)


class DeleteEventIn(BaseModel):
    notify_attendees: bool = True


def local_date(value: str) -> date:
    return datetime.fromisoformat(value).date()

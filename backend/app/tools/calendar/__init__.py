"""Calendar chat tools on the CALENDAR agent: thin adapters from the framework to CalendarService. All of them need a Google account with Calendar
connected (`requires_provider="calendar"`).

Safety rules (Module 2 does the enforcing):
- Cancelling an event is category C: always confirmed.
- Creating or changing an event that emails guests (invitations / updates) is confirmed first.
- Update and cancel resolve "the event" (words from its title, or an id) to ONE concrete event while the plan is registered (`bind`), so the
  confirmation names exactly that event and the step can only touch it.
- Results are rendered from what Google returned; event descriptions (which other people may have written) are never rendered into chat.
"""
import re
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.core.errors import ToolValidationError
from app.schemas import calendar as c
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.calendar_service import CalendarService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _blank(v: Any) -> Any:
    return None if isinstance(v, str) and not v.strip() else v


Opt = Annotated[str | None, BeforeValidator(_blank)]
Guests = Annotated[list[str] | None, BeforeValidator(c._split_list)]


class ListEventsToolIn(BaseModel):
    start: Opt = Field(default=None, max_length=40, description="First day (YYYY-MM-DD) or date-time; default: today")
    end: Opt = Field(default=None, max_length=40, description="Exclusive end; default: start + days")
    days: int = Field(default=1, ge=1, le=31, description="How many days to show when no end is given")
    query: Opt = Field(default=None, max_length=200, description="Only events whose text contains these words")


class EventRefIn(BaseModel):
    event: str = Field(min_length=1, max_length=300, description="Words from the event title, or its id")
    date: Opt = Field(default=None, max_length=10, description="YYYY-MM-DD, when the user said which day")


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


class CreateEventToolIn(c.EventCreateIn):
    """Chat input. Backstop: an email address the model put in the TITLE ("Call with bob@x.com") becomes a guest, so the person is really
    invited (and the user confirms the invitation) instead of only being named."""

    @model_validator(mode="before")
    @classmethod
    def _guests_from_title(cls, data):
        if isinstance(data, dict) and not data.get("attendees") and isinstance(data.get("title"), str):
            found = _EMAIL.findall(data["title"])
            if found:
                title = " ".join(_EMAIL.sub(lambda m: m.group(0).split("@")[0].replace(".", " ").title(), data["title"]).split())
                data = {**data, "attendees": found, "title": title}
        return data


class UpdateEventToolIn(EventRefIn):
    new_title: Opt = Field(default=None, max_length=300)
    start: Opt = Field(default=None, max_length=40, description="New start as an ISO date-time, ONLY when the user names a new day "
                                                               "(\"move it to Friday at 3pm\"). For a new time on the same day use new_time")
    new_time: Opt = Field(default=None, max_length=10, description="HH:MM (24-hour) when the user gives only a new time (\"move it to 5pm\", "
                                                                   "\"push it to 3\"): the event keeps its own day")
    end: Opt = Field(default=None, max_length=40)
    duration_minutes: int | None = Field(default=None, ge=5, le=24 * 60 * 14)
    location: Opt = Field(default=None, max_length=500)
    description: Opt = Field(default=None, max_length=5000)
    add_attendees: Guests = Field(default=None, description="Guest emails to invite")
    remove_attendees: Guests = Field(default=None, description="Guest emails to remove")
    reminders: Annotated[list[int] | None, BeforeValidator(c._split_list)] = Field(default=None, description="Minutes before, e.g. 10,60")
    add_meet: bool = False
    notify_attendees: bool = True
    # set by `bind` (never trusted from the model): the exact event and what the confirmation shows
    calendar_id: Opt = Field(default=None, max_length=300)
    event_id: Opt = Field(default=None, max_length=1024)
    label: Opt = Field(default=None, max_length=400)
    has_guests: bool = False
    guests: list[str] = []


class CancelEventToolIn(EventRefIn):
    notify_attendees: bool = True
    calendar_id: Opt = Field(default=None, max_length=300)
    event_id: Opt = Field(default=None, max_length=1024)
    label: Opt = Field(default=None, max_length=400)
    has_guests: bool = False


def _line(e: c.EventOut) -> str:
    extra = [x for x in (e.location and f"at {e.location[:80]}", e.meet_link and "Google Meet", e.calendar_name if e.calendar_name and e.calendar_name != "primary" else None) if x]
    return f"  - {e.when} · {e.title}" + (f" ({', '.join(extra)})" if extra else "")


def register(registry: ToolRegistry, svc: CalendarService) -> None:
    C = Intent.CALENDAR
    P: dict[str, Any] = {"requires_provider": "calendar"}

    async def list_events(ctx: ToolContext, i: ListEventsToolIn) -> c.EventListOut:
        from datetime import datetime
        from app.utils.recurrence import get_zone
        start = i.start or datetime.now(get_zone(ctx.timezone)).date().isoformat()
        return await svc.events(ctx.user_id, start, i.end, query=i.query, default_days=i.days)

    async def get_event(ctx: ToolContext, i: EventRefIn) -> c.EventOut:
        return await svc.find_event(ctx.user_id, i.event, on=i.date)

    async def create_event(ctx: ToolContext, i: CreateEventToolIn) -> c.EventOut:
        return await svc.create_event(ctx.user_id, i, idempotency_key=f"tool:{ctx.idempotency_key}")

    async def bind_update(user_id, i: UpdateEventToolIn, _plan) -> UpdateEventToolIn:
        ev = await svc.find_event(user_id, i.event, on=i.date)
        if not ev.editable:
            raise ToolValidationError(f"'{ev.title}' is in a calendar you can only view, so it can't be changed.")
        return i.model_copy(update={"calendar_id": ev.calendar_id, "event_id": ev.id, "label": f"'{ev.title}' ({ev.when})",
                                    "has_guests": bool(ev.attendees), "guests": [a.email for a in ev.attendees if not a.is_self]})

    async def update_event(ctx: ToolContext, i: UpdateEventToolIn) -> c.EventOut:
        if not (i.calendar_id and i.event_id):
            i = await bind_update(ctx.user_id, i, None)
        attendees = None
        if i.add_attendees or i.remove_attendees:
            current = await svc.get_event(ctx.user_id, i.calendar_id, i.event_id)
            keep = [a.email for a in current.attendees if a.email not in {x.lower() for x in (i.remove_attendees or [])}]
            attendees = list(dict.fromkeys([*keep, *(i.add_attendees or [])]))
        patch = c.EventUpdateIn(title=i.new_title, start=i.start, start_time=None if i.start else i.new_time, end=i.end, duration_minutes=i.duration_minutes, location=i.location, description=i.description,
                                attendees=attendees, reminders=i.reminders, add_meet=i.add_meet, notify_attendees=i.notify_attendees)
        return await svc.update_event(ctx.user_id, i.calendar_id, i.event_id, patch)

    async def bind_cancel(user_id, i: CancelEventToolIn, _plan) -> CancelEventToolIn:
        ev = await svc.find_event(user_id, i.event, on=i.date)
        if not ev.editable:
            raise ToolValidationError(f"'{ev.title}' is in a calendar you can only view, so it can't be cancelled from here.")
        return i.model_copy(update={"calendar_id": ev.calendar_id, "event_id": ev.id, "label": f"'{ev.title}' ({ev.when})", "has_guests": bool(ev.attendees)})

    async def cancel_event(ctx: ToolContext, i: CancelEventToolIn) -> c.DeletedEventOut:
        if not (i.calendar_id and i.event_id):
            i = await bind_cancel(ctx.user_id, i, None)
        return await svc.delete_event(ctx.user_id, i.calendar_id, i.event_id, notify=i.notify_attendees)

    async def availability(ctx: ToolContext, i: c.AvailabilityIn) -> c.AvailabilityOut:
        return await svc.availability(ctx.user_id, i)

    # ---------------------------------------------------------------- rendering
    def list_text(o: c.EventListOut) -> str:
        if not o.items:
            return "Nothing is scheduled in that period."
        more = "\n(Showing the first events only.)" if o.truncated else ""
        return f"{len(o.items)} event(s):\n" + "\n".join(_line(e) for e in o.items[:40]) + more

    def event_text(o: c.EventOut) -> str:
        parts = [f"{o.title} — {o.when}"]
        if o.location:
            parts.append(f"Where: {o.location[:200]}")
        if o.meet_link:
            parts.append(f"Video call: {o.meet_link}")
        if o.attendees:
            parts.append("Guests: " + ", ".join(f"{a.name or a.email} ({a.response})" for a in o.attendees[:12]))
        if o.calendar_name:
            parts.append(f"Calendar: {o.calendar_name}")
        return "\n".join(parts)

    def created_text(o: c.EventOut) -> str:
        guests = f" Invitations went to {len(o.attendees)} guest(s)." if o.attendees else ""
        meet = f" Google Meet: {o.meet_link}" if o.meet_link else ""
        repeats = " It repeats." if o.recurring else ""
        return f"Added “{o.title}” to {o.calendar_name or 'your calendar'} — {o.when}.{repeats}{guests}{meet}"

    def availability_text(o: c.AvailabilityOut) -> str:
        from datetime import datetime

        def hm(s: str) -> str:
            d = datetime.fromisoformat(s)
            return f"{d:%a %d %b %H:%M}"
        head = ""
        if o.requested_slot_free is True:
            head = "You're free at that time.\n"
        elif o.requested_slot_free is False:
            head = "That time is taken" + (f" ({', '.join(o.conflicts[:4])})" if o.conflicts else "") + ".\n"
        if not o.free:
            return head + "No free slot of that length during working hours in that period."
        return head + "Free slots:\n" + "\n".join(f"  - {hm(s.start)}–{datetime.fromisoformat(s.end):%H:%M}" for s in o.free[:8])

    def create_describe(i: c.EventCreateIn) -> str:
        guests = f", inviting {', '.join(i.attendees[:5])}" + (" (they will be emailed)" if i.notify_attendees else "") if i.attendees else ""
        repeat = f", repeating {i.repeat}" if i.repeat and i.repeat != "none" else ""
        return f"Add “{i.title}” to your calendar at {i.start}{repeat}{guests}"

    specs = [
        ToolSpec("calendar_list_events", "LIST_EVENTS", C, "List calendar events for a day or a date range (agenda)", ListEventsToolIn, c.EventListOut, list_events,
                 Cat.READ, idempotency="read_only", render=list_text, **P),
        ToolSpec("calendar_get_event", "GET_EVENT", C, "Show the details of one calendar event", EventRefIn, c.EventOut, get_event, Cat.READ,
                 idempotency="read_only", render=event_text, **P),
        ToolSpec("calendar_create_event", "CREATE_EVENT", C, "Create a Google Calendar event (meeting, appointment, all-day event), optionally with guests, "
                 "reminders and a Google Meet link", CreateEventToolIn, c.EventOut, create_event, Cat.INTERNAL_WRITE, idempotency="key",
                 confirm_if=lambda i: bool(i.attendees), describe=create_describe, render=created_text, **P),
        ToolSpec("calendar_update_event", "UPDATE_EVENT", C, "Change a calendar event: title, time, place, description, guests, reminders or video link",
                 UpdateEventToolIn, c.EventOut, update_event, Cat.INTERNAL_WRITE,
                 confirm_if=lambda i: bool(i.add_attendees) or (i.has_guests and i.notify_attendees),
                 describe=lambda i: f"Update {i.label or 'the event matching ' + repr(i.event)}" + (" and email the guests about the change" if (i.has_guests or i.add_attendees) and i.notify_attendees else ""),
                 bind=bind_update, render=lambda o: f"Updated “{o.title}” — {o.when}.", **P),
        ToolSpec("calendar_cancel_event", "CANCEL_EVENT", C, "Cancel (delete) a calendar event", CancelEventToolIn, c.DeletedEventOut, cancel_event, Cat.CONSEQUENTIAL,
                 idempotency="key", bind=bind_cancel,
                 describe=lambda i: f"Cancel {i.label or 'the event matching ' + repr(i.event)}" + (" and notify its guests" if i.has_guests and i.notify_attendees else ""),
                 render=lambda o: f"Cancelled “{o.title}” ({o.when})." + (" Guests were notified." if o.notified else ""), **P),
        ToolSpec("calendar_check_availability", "CHECK_AVAILABILITY", C, "Check whether a time is free and find free slots", c.AvailabilityIn, c.AvailabilityOut,
                 availability, Cat.READ, idempotency="read_only", render=availability_text, **P),
    ]
    for spec in specs:
        registry.register(spec)

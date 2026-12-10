"""Google Calendar for one LifeOS user: connection status, calendars, events (list / get / create / update / delete) and availability.

Calendar rides on the user's connected Google account: the connection record, encrypted tokens and refresh logic are the email module's, and a
connection counts for Calendar when its granted scopes include Calendar and the user has not switched Calendar off. Every call is scoped to the
authenticated user; nothing here trusts ids that came from a model without resolving them against the user's own calendars first.

Times: the user's timezone (profile setting) interprets local inputs such as "2026-11-30T15:00" and formats every output.
"""
import asyncio
import time as _time
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from bson import ObjectId

from app.calendar.google import CalendarInfo, Event, EventWrite, GoogleCalendarClient, calendar_access, event_id_for
from app.core.config import Settings
from app.core.errors import (AmbiguousReferenceError, CalendarNotConfiguredError, CalendarReauthRequiredError, CalendarScopeError, ProviderNotConnectedError,
                             RecordNotFoundError, ToolValidationError)
from app.core.logging import audit
from app.mail.providers.base import AccountRef
from app.mail.repositories import ConnectionRepository
from app.schemas import calendar as c
from app.services.mail.account_service import AccountService
from app.services.refs import split_choice
from app.utils.recurrence import get_zone
from app.utils.time import utcnow

CALENDAR_CACHE_SECONDS = 300
MAX_RANGE_DAYS = 366  # the "All events" list can show up to a year at once
MAX_EVENTS = 3000
MAX_PER_CALENDAR = 2500
FETCH_CONCURRENCY = 4
NOT_CONNECTED = "Google Calendar is not connected. Connect it on the Calendar page first."


def fmt_when(ev: Event, zone: ZoneInfo) -> str:
    if ev.all_day and ev.start_date:
        last = (ev.end_date - timedelta(days=1)) if ev.end_date else ev.start_date
        if last <= ev.start_date:
            return f"{ev.start_date:%a %d %b %Y} (all day)"
        return f"{ev.start_date:%a %d %b} – {last:%a %d %b %Y} (all day)"
    if ev.start is None:
        return "time not set"
    s = ev.start.astimezone(zone)
    e = (ev.end or ev.start).astimezone(zone)
    if s.date() == e.date():
        return f"{s:%a %d %b %Y}, {s:%H:%M}–{e:%H:%M}"
    return f"{s:%a %d %b %Y, %H:%M} – {e:%a %d %b %Y, %H:%M}"


RRULE_FREQ = {"daily": "FREQ=DAILY", "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "weekly": "FREQ=WEEKLY", "monthly": "FREQ=MONTHLY",
              "yearly": "FREQ=YEARLY"}


def rrule(repeat: str, until: str | None, count: int | None) -> list[str] | None:
    """Google's recurrence rule for a repeating event (weekly/monthly repeat on the start's weekday/day of month), or None for a single event."""
    if not repeat or repeat == "none":
        return None
    rule = f"RRULE:{RRULE_FREQ[repeat]}"
    if count:
        rule += f";COUNT={count}"
    elif until:
        try:
            rule += f";UNTIL={date.fromisoformat(until[:10]):%Y%m%d}T235959Z"
        except ValueError:
            raise ToolValidationError("The last date of the repeating event must look like 2026-12-31.") from None
    return [rule]


def _local(value: str, zone: ZoneInfo) -> datetime:
    """ISO text -> naive LOCAL wall-clock time in `zone` (an explicit offset is converted into the zone first)."""
    d = datetime.fromisoformat(value)
    if d.tzinfo is not None:
        d = d.astimezone(zone).replace(tzinfo=None)
    return d


def _is_date(value: str) -> bool:
    return "T" not in value and " " not in value


def _aware(naive_local: datetime, zone: ZoneInfo) -> datetime:
    return naive_local.replace(tzinfo=zone, fold=0).astimezone(timezone.utc)


class CalendarService:
    def __init__(self, settings: Settings, accounts: AccountService, connections: ConnectionRepository, client: GoogleCalendarClient, users: Any) -> None:
        self._s = settings
        self._accounts = accounts
        self._connections = connections
        self._client = client
        self._users = users
        self._cal_cache: dict[str, tuple[float, list[CalendarInfo]]] = {}

    # ------------------------------------------------------------------ helpers
    async def timezone(self, user_id: ObjectId) -> str:
        user = await self._users.get_by_id(user_id)
        return user.preferences.timezone if user else "UTC"

    async def _zone(self, user_id: ObjectId) -> tuple[str, ZoneInfo]:
        name = await self.timezone(user_id)
        try:
            return name, get_zone(name)
        except ValueError:
            return "UTC", ZoneInfo("UTC")

    @staticmethod
    def _uses_calendar(doc: dict[str, Any]) -> bool:
        return doc.get("provider") == "gmail" and doc.get("calendar_enabled") is not False and calendar_access(doc.get("scopes", [])) != "none"

    async def _connection(self, user_id: ObjectId) -> dict[str, Any] | None:
        usable = [d for d in await self._connections.usable(user_id) if self._uses_calendar(d)]
        if not usable:
            return None
        usable.sort(key=lambda d: d.get("status") != "active")  # an active connection wins over one needing re-authorisation
        return usable[0]

    async def _account(self, user_id: ObjectId, *, write: bool = False) -> AccountRef:
        doc = await self._connection(user_id)
        if doc is None:
            raise ProviderNotConnectedError(NOT_CONNECTED)
        if doc.get("status") == "needs_reauth":
            raise CalendarReauthRequiredError()
        if write and calendar_access(doc.get("scopes", [])) != "read_write":
            raise CalendarScopeError("Google Calendar was connected read-only, so I can't change events. Reconnect it with permission to edit.")
        return AccountService.ref(doc)

    async def calendars(self, user_id: ObjectId, *, fresh: bool = False) -> list[CalendarInfo]:
        account = await self._account(user_id)
        key = f"{user_id}:{account.connection_id}"
        hit = self._cal_cache.get(key)
        if hit and not fresh and hit[0] > _time.monotonic():
            return hit[1]
        cals = await self._client.calendars(account)
        cals.sort(key=lambda x: (not x.primary, x.access_role not in ("owner", "writer"), x.name.lower()))
        self._cal_cache[key] = (_time.monotonic() + CALENDAR_CACHE_SECONDS, cals)
        return cals

    async def _calendar(self, user_id: ObjectId, ref: str | None, *, write: bool) -> CalendarInfo:
        cals = await self.calendars(user_id)
        if not cals:
            raise RecordNotFoundError("No calendars were found in your Google account.")
        if not ref:
            chosen = next((x for x in cals if x.primary), cals[0])
        else:
            wanted = ref.strip().lower()
            matches = [x for x in cals if x.id.lower() == wanted] or [x for x in cals if x.name.lower() == wanted] or [x for x in cals if wanted in x.name.lower()]
            if not matches:
                raise RecordNotFoundError(f"No calendar called '{ref[:80]}'. Your calendars: {', '.join(x.name for x in cals[:10])}.")
            if len(matches) > 1:
                raise AmbiguousReferenceError(f"Several calendars match '{ref[:80]}': {', '.join(x.name for x in matches[:8])}. Which one?")
            chosen = matches[0]
        if write and not chosen.writable:
            raise CalendarScopeError(f"You can only view '{chosen.name}', so events can't be added or changed there.")
        return chosen

    def _out(self, ev: Event, cals: dict[str, CalendarInfo], zone: ZoneInfo, *, can_write: bool) -> c.EventOut:
        cal = cals.get(ev.calendar_id)
        if ev.all_day:
            start = (ev.start_date or date.today()).isoformat()
            end = (ev.end_date or ev.start_date or date.today()).isoformat()
        else:
            start = (ev.start or utcnow()).astimezone(zone).isoformat(timespec="minutes")
            end = (ev.end or ev.start or utcnow()).astimezone(zone).isoformat(timespec="minutes")
        return c.EventOut(
            id=ev.id, calendar_id=ev.calendar_id, calendar_name=cal.name if cal else None, title=ev.title, description=ev.description, location=ev.location,
            all_day=ev.all_day, start=start, end=end, status=ev.status,
            attendees=[c.AttendeeOut(**a.model_dump()) for a in ev.attendees], organizer=ev.organizer, organizer_self=ev.organizer_self,
            html_link=ev.html_link, meet_link=ev.meet_link, reminders_default=ev.reminders_default, reminders=ev.reminders, recurring=ev.recurring,
            color=ev.color or (cal.color if cal else "#039be5"), busy=ev.transparency != "transparent", editable=bool(can_write and cal and cal.writable),
            when=fmt_when(ev, zone))

    @staticmethod
    def _calendar_out(x: CalendarInfo) -> c.CalendarOut:
        return c.CalendarOut(id=x.id, name=x.name, primary=x.primary, color=x.color, access_role=x.access_role, writable=x.writable, time_zone=x.time_zone,
                             selected=x.selected)

    async def _can_write(self, user_id: ObjectId) -> bool:
        doc = await self._connection(user_id)
        return bool(doc and calendar_access(doc.get("scopes", [])) == "read_write")

    # ------------------------------------------------------------------ connection
    async def status(self, user_id: ObjectId) -> c.CalendarStatusOut:
        tz, _ = await self._zone(user_id)
        google = [d for d in await self._connections.usable(user_id) if d.get("provider") == "gmail"]
        doc = await self._connection(user_id)
        if doc is None:
            return c.CalendarStatusOut(configured=self._accounts.configured(), connected=False, google_accounts=[d["email"] for d in google], time_zone=tz)
        return c.CalendarStatusOut(configured=self._accounts.configured(), connected=True, account=doc["email"], access=calendar_access(doc.get("scopes", [])),
                                   needs_reauth=doc.get("status") == "needs_reauth", google_accounts=[d["email"] for d in google], time_zone=tz)

    async def authorize(self, user_id: ObjectId, *, access: Literal["read", "read_write"] = "read_write", account: str | None = None,
                        return_to: str | None = None) -> str:
        """Google sign-in that adds Calendar to a connected Google account (keeping its mail permission as it is), or connects a new Google account
        with read-only mail access plus Calendar."""
        if not self._accounts.configured():
            raise CalendarNotConfiguredError()
        google = [d for d in await self._connections.usable(user_id) if d.get("provider") == "gmail"]
        target = None
        if account:
            target = next((d for d in google if d["email"] == account.strip().lower()), None)
        elif len(google) == 1:
            target = google[0]
        else:
            target = next((d for d in google if self._uses_calendar(d)), None)
        mail_access = (target or {}).get("access", "read")
        hint = target["email"] if target else (account.strip().lower() if account else None)
        audit("calendar_connect_started", user_id=str(user_id), access=access)
        return await self._accounts.authorize(user_id, "gmail", access=mail_access, return_to=return_to or "/calendar", login_hint=hint, calendar=access)

    async def disconnect(self, user_id: ObjectId) -> None:
        """Stops LifeOS using Calendar on this Google account. Mail keeps working. (Google keeps the grant until the account is disconnected or the
        permission is removed in the Google account settings.)"""
        doc = await self._connection(user_id)
        if doc is None:
            return
        await self._connections.set(user_id, doc["_id"], {"calendar_enabled": False})
        self._cal_cache.pop(f"{user_id}:{doc['_id']}", None)
        audit("calendar_disconnected", user_id=str(user_id), connection_id=str(doc["_id"]))

    # ------------------------------------------------------------------ reading
    async def list_calendars(self, user_id: ObjectId, *, fresh: bool = False) -> list[c.CalendarOut]:
        return [self._calendar_out(x) for x in await self.calendars(user_id, fresh=fresh)]

    def _window(self, start: str, end: str | None, zone: ZoneInfo, *, default_days: int = 1) -> tuple[datetime, datetime]:
        s_local = _local(start, zone) if not _is_date(start) else datetime.combine(date.fromisoformat(start), time())
        if end:
            e_local = _local(end, zone) if not _is_date(end) else datetime.combine(date.fromisoformat(end), time())
            if _is_date(end) and _is_date(start) and e_local <= s_local:
                e_local = s_local + timedelta(days=1)
        else:
            e_local = datetime.combine(s_local.date() + timedelta(days=default_days), time())
        if e_local <= s_local:
            raise ToolValidationError("The end of the range must be after its start.")
        if e_local - s_local > timedelta(days=MAX_RANGE_DAYS):
            raise ToolValidationError(f"Pick a range of at most {MAX_RANGE_DAYS} days.")
        return _aware(s_local, zone), _aware(e_local, zone)

    async def events(self, user_id: ObjectId, start: str, end: str | None = None, *, calendar_ids: list[str] | None = None, query: str | None = None,
                     default_days: int = 1) -> c.EventListOut:
        tz, zone = await self._zone(user_id)
        t0, t1 = self._window(start, end, zone, default_days=default_days)
        account = await self._account(user_id)
        cals = await self.calendars(user_id)
        by_id = {x.id: x for x in cals}
        chosen = [by_id[i] for i in (calendar_ids or []) if i in by_id] if calendar_ids else [x for x in cals if x.selected]
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def one(cal: CalendarInfo) -> list[Event]:
            async with gate:
                return await self._client.events(account, cal.id, t0, t1, query=query, limit=MAX_PER_CALENDAR)
        batches = await asyncio.gather(*(one(x) for x in chosen))
        merged = [e for b in batches for e in b]
        def starts(e: Event) -> datetime:
            if e.start is not None:
                return e.start
            return _aware(datetime.combine(e.start_date, time()), zone) if e.start_date else utcnow()
        merged.sort(key=lambda e: (starts(e), not e.all_day, e.title.lower()))
        can_write = await self._can_write(user_id)
        truncated = len(merged) > MAX_EVENTS or any(len(b) >= MAX_PER_CALENDAR for b in batches)
        return c.EventListOut(items=[self._out(e, by_id, zone, can_write=can_write) for e in merged[:MAX_EVENTS]], start=t0.astimezone(zone).isoformat(timespec="minutes"),
                              end=t1.astimezone(zone).isoformat(timespec="minutes"), time_zone=tz, calendars=[self._calendar_out(x) for x in cals], truncated=truncated)

    async def get_event(self, user_id: ObjectId, calendar_id: str, event_id: str) -> c.EventOut:
        cal = await self._calendar(user_id, calendar_id, write=False)
        _, zone = await self._zone(user_id)
        ev = await self._client.get_event(await self._account(user_id), cal.id, event_id)
        return self._out(ev, {cal.id: cal}, zone, can_write=await self._can_write(user_id))

    async def find_event(self, user_id: ObjectId, ref: str, *, on: str | None = None) -> c.EventOut:
        """An event from words in its title (optionally on a given day), an event id, or "calendar_id/event_id". Searches from yesterday to 90 days ahead."""
        ref = ref.strip()
        if "/" in ref and " " not in ref:
            cal_id, _, ev_id = ref.rpartition("/")
            try:
                return await self.get_event(user_id, cal_id, ev_id)
            except RecordNotFoundError:
                pass
        tz, zone = await self._zone(user_id)
        ref, chosen_when = split_choice(ref)  # "Team sync (Mon 30 Nov 2026, 10:00–10:30)": a choice from an earlier "which one?" list
        if on:
            start, end = on, None
        else:
            today = datetime.now(zone).date()
            start, end = (today - timedelta(days=1)).isoformat(), (today + timedelta(days=90)).isoformat()
        listing = await self.events(user_id, start, end, query=ref if len(ref) >= 2 else None)
        items = listing.items
        if not items and " " not in ref:  # maybe an id
            for cal in await self.calendars(user_id):
                try:
                    return await self.get_event(user_id, cal.id, ref)
                except (RecordNotFoundError, CalendarScopeError):
                    continue
        if chosen_when:
            picked = [e for e in items if e.title.lower() == ref.lower() and e.when == chosen_when]
            if picked:
                return picked[0]
        exact = [e for e in items if e.title.lower() == ref.lower()]
        matches = exact or [e for e in items if ref.lower() in e.title.lower()] or items
        if not matches:
            raise RecordNotFoundError(f"I couldn't find an event matching '{ref[:80]}'" + (f" on {on}." if on else " between yesterday and the next 90 days."))
        if len(matches) > 1:
            upcoming = [e for e in matches if (e.all_day or datetime.fromisoformat(e.end) >= datetime.now(zone))]
            if len(upcoming) == 1:
                return upcoming[0]
            if len({(e.title.lower(), e.when) for e in matches}) == 1:  # the same event twice (a duplicate): not a real choice
                return matches[0]
            options = list(dict.fromkeys(f"{e.title} ({e.when})" for e in matches))[:6]
            raise AmbiguousReferenceError("Several events match: " + "; ".join(f"'{e.title}' ({e.when})" for e in matches[:6]) + ". Which one?",
                                          details=[{"option": o} for o in options])
        return matches[0]

    # ------------------------------------------------------------------ writing
    def _timing(self, start: str, end: str | None, duration: int | None, all_day: bool, zone: ZoneInfo) -> dict[str, Any]:
        if all_day or _is_date(start):
            first = datetime.fromisoformat(start).date()
            last = datetime.fromisoformat(end).date() if end else first  # inclusive last day (what people say)
            if last < first:
                raise ToolValidationError("The event can't end before it starts.")
            if duration and not end:
                last = first + timedelta(days=max(0, (duration // (24 * 60)) - 1))
            return {"all_day": True, "start_date": first, "end_date": last + timedelta(days=1)}
        s = _local(start, zone)
        if end and _is_date(end):
            raise ToolValidationError("Give the end as a time too (e.g. 2026-11-30T16:00), or leave it out to use the duration.")
        e = _local(end, zone) if end else s + timedelta(minutes=duration or 60)
        if e <= s:
            raise ToolValidationError("The event must end after it starts.")
        if e - s > timedelta(days=14):
            raise ToolValidationError("A timed event can last at most 14 days. Use an all-day event for longer periods.")
        return {"all_day": False, "start_local": s, "end_local": e}

    async def create_event(self, user_id: ObjectId, i: c.EventCreateIn, *, idempotency_key: str) -> c.EventOut:
        tz, zone = await self._zone(user_id)
        account = await self._account(user_id, write=True)
        cal = await self._calendar(user_id, i.calendar, write=True)
        timing = self._timing(i.start, i.end, i.duration_minutes, i.all_day, zone)
        write = EventWrite(title=i.title, description=i.description, location=i.location, time_zone=tz, attendees=i.attendees or None,
                           reminders=i.reminders, add_meet=i.add_meet, recurrence=rrule(i.repeat, i.repeat_until, i.repeat_count), **timing)
        notify = bool(i.attendees) and i.notify_attendees
        ev = await self._client.insert_event(account, cal.id, write, event_id=event_id_for(f"{user_id}:{idempotency_key}"), notify=notify)
        audit("calendar_event_created", user_id=str(user_id), calendar=cal.id if cal.primary is False else "primary", guests=len(i.attendees or []), notified=notify)
        return self._out(ev, {cal.id: cal}, zone, can_write=True)

    async def update_event(self, user_id: ObjectId, calendar_id: str, event_id: str, patch: c.EventUpdateIn) -> c.EventOut:
        if not patch.changes_anything():
            raise ToolValidationError("Tell me what to change: the title, time, place, description, guests or reminders.")
        tz, zone = await self._zone(user_id)
        account = await self._account(user_id, write=True)
        cal = await self._calendar(user_id, calendar_id, write=True)
        current = await self._client.get_event(account, cal.id, event_id)
        write = EventWrite(title=patch.title, description=patch.description, location=patch.location, attendees=patch.attendees, reminders=patch.reminders,
                           add_meet=patch.add_meet, time_zone=tz)
        if patch.start is None and patch.start_time is not None:  # a new time on the event's own day
            day = current.start.astimezone(zone).date() if current.start else (current.start_date or utcnow().astimezone(zone).date())
            patch = patch.model_copy(update={"start": f"{day.isoformat()}T{patch.start_time}", "all_day": False if current.all_day else patch.all_day})
        if patch.start is not None or patch.end is not None or patch.duration_minutes is not None or patch.all_day is not None:
            all_day = patch.all_day if patch.all_day is not None else (current.all_day if patch.start is None else _is_date(patch.start))
            if patch.start is not None:
                start = patch.start
            elif current.all_day and current.start_date:
                start = current.start_date.isoformat()
            else:
                start = (current.start or utcnow()).astimezone(zone).replace(tzinfo=None).isoformat(timespec="minutes")
            if all_day and not _is_date(start):
                start = start[:10]
            if not all_day and _is_date(start):
                start = f"{start}T09:00"
            duration = patch.duration_minutes
            if duration is None and patch.end is None:  # moving an event keeps its length
                if current.all_day and current.start_date and current.end_date:
                    duration = (current.end_date - current.start_date).days * 24 * 60
                elif current.start and current.end:
                    duration = int((current.end - current.start).total_seconds() // 60)
                if all_day != current.all_day:
                    duration = None
            write = write.model_copy(update=self._timing(start, patch.end, duration, all_day, zone))
        notify = patch.notify_attendees and bool(current.attendees or patch.attendees)
        ev = await self._client.patch_event(account, cal.id, event_id, write, notify=notify)
        audit("calendar_event_updated", user_id=str(user_id), notified=notify)
        return self._out(ev, {cal.id: cal}, zone, can_write=True)

    async def delete_event(self, user_id: ObjectId, calendar_id: str, event_id: str, *, notify: bool = True) -> c.DeletedEventOut:
        _, zone = await self._zone(user_id)
        account = await self._account(user_id, write=True)
        cal = await self._calendar(user_id, calendar_id, write=True)
        current = await self._client.get_event(account, cal.id, event_id)
        notify = notify and bool(current.attendees)
        await self._client.delete_event(account, cal.id, event_id, notify=notify)
        audit("calendar_event_deleted", user_id=str(user_id), notified=notify)
        return c.DeletedEventOut(id=event_id, title=current.title, when=fmt_when(current, zone), notified=notify)

    # ------------------------------------------------------------------ availability
    async def availability(self, user_id: ObjectId, i: c.AvailabilityIn) -> c.AvailabilityOut:
        tz, zone = await self._zone(user_id)
        slot_requested = not _is_date(i.start)
        if slot_requested and not i.end:
            s_local = _local(i.start, zone)
            window_start, window_end = datetime.combine(s_local.date(), time()), datetime.combine(s_local.date() + timedelta(days=1), time())
            t0, t1 = _aware(window_start, zone), _aware(window_end, zone)
        else:
            t0, t1 = self._window(i.start, i.end, zone)
        account = await self._account(user_id)
        cals = [x for x in await self.calendars(user_id) if x.selected]
        busy = await self._client.free_busy(account, [x.id for x in cals], t0, t1)
        merged: list[list[datetime]] = []
        for s, e in busy:
            if merged and s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        ws, we = datetime.strptime(i.work_start, "%H:%M").time(), datetime.strptime(i.work_end, "%H:%M").time()
        need = timedelta(minutes=i.duration_minutes)
        free: list[c.BusySlot] = []
        day = t0.astimezone(zone).date()
        while _aware(datetime.combine(day, time()), zone) < t1 and len(free) < 40:
            open_s = max(_aware(datetime.combine(day, ws), zone), t0, utcnow())
            open_e = min(_aware(datetime.combine(day, we), zone), t1)
            cursor = open_s
            for s, e in merged:
                if e <= cursor or s >= open_e:
                    continue
                if s - cursor >= need:
                    free.append(c.BusySlot(start=cursor.astimezone(zone).isoformat(timespec="minutes"), end=s.astimezone(zone).isoformat(timespec="minutes")))
                cursor = max(cursor, e)
            if open_e - cursor >= need:
                free.append(c.BusySlot(start=cursor.astimezone(zone).isoformat(timespec="minutes"), end=open_e.astimezone(zone).isoformat(timespec="minutes")))
            day += timedelta(days=1)
        requested_free, conflicts = None, []
        if slot_requested:
            rs = _aware(_local(i.start, zone), zone)
            re_ = _aware(_local(i.end, zone), zone) if i.end and not _is_date(i.end) else rs + need
            requested_free = not any(s < re_ and e > rs for s, e in merged)
            if not requested_free:
                listing = await self.events(user_id, rs.astimezone(zone).replace(tzinfo=None).isoformat(timespec="minutes"),
                                            re_.astimezone(zone).replace(tzinfo=None).isoformat(timespec="minutes"))
                conflicts = [e.title for e in listing.items if e.busy][:10]
        return c.AvailabilityOut(start=t0.astimezone(zone).isoformat(timespec="minutes"), end=t1.astimezone(zone).isoformat(timespec="minutes"), time_zone=tz,
                                 busy=[c.BusySlot(start=s.astimezone(zone).isoformat(timespec="minutes"), end=e.astimezone(zone).isoformat(timespec="minutes"))
                                       for s, e in merged],
                                 free=free, requested_slot_free=requested_free, conflicts=conflicts)

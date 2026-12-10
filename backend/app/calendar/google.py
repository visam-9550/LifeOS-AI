"""Google Calendar: the ONLY module that knows the Calendar v3 HTTP API and its JSON shapes.

Calendar is a capability of the user's connected Google account (the same OAuth connection and encrypted tokens as Gmail); the token
source hands out a valid access token and refreshes it. Scopes: `calendar.readonly` (calendars, events, free/busy) and, for editing,
`calendar.events`.

Error mapping (what the service relies on):
  401 -> one refresh-and-retry, then CalendarReauthRequiredError     403 (scope) -> CalendarScopeError     404/410 -> RecordNotFoundError
  429 / rate-limit 403 -> CalendarRateLimitedError                    5xx / network (reads, retried) -> CalendarUnavailableError
  WRITES: a definite 4xx = not changed. A timeout, network error after the request left, or a 5xx = CalendarWriteUnknownError (it MAY have taken
  effect). Creating is made safe to repeat by choosing the event id ourselves (derived from the request's idempotency key): Google answers 409
  for a second insert with the same id, and the existing event is returned instead of a duplicate.
"""
import asyncio
import base64
import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal, Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import (CalendarRateLimitedError, CalendarReauthRequiredError, CalendarScopeError, CalendarUnavailableError,
                             CalendarWriteUnknownError, EmailProviderUnavailableError, EmailReauthRequiredError, RecordNotFoundError)
from app.mail.providers.base import AccountRef

API = "https://www.googleapis.com/calendar/v3"
SCOPE_CAL_READ = "https://www.googleapis.com/auth/calendar.readonly"
SCOPE_CAL_EVENTS = "https://www.googleapis.com/auth/calendar.events"
SCOPE_CAL_FULL = "https://www.googleapis.com/auth/calendar"
CALENDAR_SCOPES: dict[str, tuple[str, ...]] = {"read": (SCOPE_CAL_READ,), "read_write": (SCOPE_CAL_READ, SCOPE_CAL_EVENTS)}
MAX_EVENTS_PER_CALENDAR = 250

# Google's fixed event colour palette (Calendar API /colors, "event" section). An event without its own colour uses its calendar's colour.
EVENT_COLORS = {"1": "#7986cb", "2": "#33b679", "3": "#8e24aa", "4": "#e67c73", "5": "#f6bf26", "6": "#f4511e", "7": "#039be5", "8": "#616161",
                "9": "#3f51b5", "10": "#0b8043", "11": "#d50000"}

CalendarAccess = Literal["none", "read", "read_write"]


def calendar_access(scopes: list[str] | tuple[str, ...]) -> CalendarAccess:
    """What the granted scopes allow on Google Calendar."""
    granted = set(scopes)
    if SCOPE_CAL_EVENTS in granted or SCOPE_CAL_FULL in granted:
        return "read_write"
    if SCOPE_CAL_READ in granted:
        return "read"
    return "none"


def event_id_for(key: str) -> str:
    """A valid Google event id (base32hex: 0-9 a-v, 5-1024 chars) derived from an idempotency key: the same request always maps to the same event."""
    return base64.b32hexencode(hashlib.sha256(key.encode()).digest()).decode().rstrip("=").lower()


# ---------------------------------------------------------------- normalised shapes
class CalendarInfo(BaseModel):
    id: str
    name: str
    primary: bool = False
    color: str = "#039be5"
    access_role: str = "reader"  # owner | writer | reader | freeBusyReader
    time_zone: str | None = None
    selected: bool = True

    @property
    def writable(self) -> bool:
        return self.access_role in ("owner", "writer")


class Attendee(BaseModel):
    email: str
    name: str | None = None
    response: str = "needsAction"  # needsAction | declined | tentative | accepted
    organizer: bool = False
    is_self: bool = False
    optional: bool = False


class Event(BaseModel):
    id: str
    calendar_id: str
    title: str
    description: str | None = None
    location: str | None = None
    all_day: bool = False
    start: datetime | None = None  # timed events (UTC)
    end: datetime | None = None
    start_date: date | None = None  # all-day events; end_date is EXCLUSIVE (Google's convention)
    end_date: date | None = None
    time_zone: str | None = None
    status: str = "confirmed"
    attendees: list[Attendee] = []
    organizer: str | None = None
    organizer_self: bool = True
    html_link: str | None = None
    meet_link: str | None = None
    reminders_default: bool = True
    reminders: list[int] = []  # minutes before
    recurring: bool = False
    recurring_event_id: str | None = None
    color: str | None = None
    transparency: str = "opaque"  # opaque = busy, transparent = free
    updated: datetime | None = None


class EventWrite(BaseModel):
    """What the service asks Google to store. Times are LOCAL wall-clock in `time_zone` for timed events."""
    title: str | None = None
    description: str | None = None
    location: str | None = None
    all_day: bool | None = None
    start_local: datetime | None = None
    end_local: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None  # exclusive
    time_zone: str | None = None
    attendees: list[str] | None = None
    reminders: list[int] | None = None  # None = keep / calendar default; [] = no reminders
    add_meet: bool = False
    recurrence: list[str] | None = None  # RFC 5545 rules, e.g. ["RRULE:FREQ=WEEKLY"]


def _dt(value: str | None, zone: str | None = None) -> datetime | None:
    """RFC 3339 -> UTC. Google includes an offset; a value without one is read in the event's own `timeZone` (UTC if unknown)."""
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        try:
            d = d.replace(tzinfo=ZoneInfo(zone) if zone else timezone.utc)
        except (ZoneInfoNotFoundError, ValueError):
            d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def parse_calendar(raw: dict[str, Any]) -> CalendarInfo:
    return CalendarInfo(id=raw["id"], name=(raw.get("summaryOverride") or raw.get("summary") or raw["id"])[:200], primary=bool(raw.get("primary")),
                        color=raw.get("backgroundColor") or "#039be5", access_role=raw.get("accessRole", "reader"), time_zone=raw.get("timeZone"),
                        selected=raw.get("selected", True) is not False)


def parse_event(raw: dict[str, Any], calendar_id: str) -> Event:
    start, end = raw.get("start") or {}, raw.get("end") or {}
    all_day = "date" in start and "dateTime" not in start
    attendees = [Attendee(email=a["email"].lower(), name=a.get("displayName"), response=a.get("responseStatus", "needsAction"), organizer=bool(a.get("organizer")),
                          is_self=bool(a.get("self")), optional=bool(a.get("optional")))
                 for a in raw.get("attendees", []) or [] if isinstance(a, dict) and a.get("email") and not a.get("resource")][:100]
    organizer = raw.get("organizer") or {}
    meet = raw.get("hangoutLink")
    if not meet:
        for ep in (raw.get("conferenceData") or {}).get("entryPoints", []) or []:
            if ep.get("entryPointType") == "video" and ep.get("uri"):
                meet = ep["uri"]
                break
    reminders = raw.get("reminders") or {}
    return Event(
        id=raw["id"], calendar_id=calendar_id, title=(raw.get("summary") or "(No title)")[:300], description=(raw.get("description") or None),
        location=(raw.get("location") or None), all_day=all_day,
        start=None if all_day else _dt(start.get("dateTime"), start.get("timeZone")), end=None if all_day else _dt(end.get("dateTime"), end.get("timeZone") or start.get("timeZone")),
        start_date=_date(start.get("date")) if all_day else None, end_date=_date(end.get("date")) if all_day else None,
        time_zone=start.get("timeZone"), status=raw.get("status", "confirmed"), attendees=attendees, organizer=(organizer.get("email") or None),
        organizer_self=bool(organizer.get("self", True)), html_link=raw.get("htmlLink"), meet_link=meet,
        reminders_default=bool(reminders.get("useDefault", True)),
        reminders=sorted({int(o["minutes"]) for o in reminders.get("overrides", []) or [] if isinstance(o, dict) and isinstance(o.get("minutes"), int)}),
        recurring=bool(raw.get("recurringEventId") or raw.get("recurrence")), recurring_event_id=raw.get("recurringEventId"),
        color=EVENT_COLORS.get(str(raw.get("colorId") or "")), transparency=raw.get("transparency", "opaque"), updated=_dt(raw.get("updated")))


def build_body(w: EventWrite, *, patch: bool) -> dict[str, Any]:
    """The Google JSON for an insert (patch=False) or a PATCH (only the fields that are set)."""
    body: dict[str, Any] = {}
    if w.title is not None:
        body["summary"] = w.title
    if w.description is not None:
        body["description"] = w.description
    if w.location is not None:
        body["location"] = w.location
    if w.all_day:
        if w.start_date is not None:
            body["start"] = {"date": w.start_date.isoformat(), "dateTime": None} if patch else {"date": w.start_date.isoformat()}
            end = w.end_date or (w.start_date + timedelta(days=1))
            body["end"] = {"date": end.isoformat(), "dateTime": None} if patch else {"date": end.isoformat()}
    elif w.start_local is not None:
        tz = w.time_zone or "UTC"
        body["start"] = {"dateTime": w.start_local.replace(tzinfo=None).isoformat(timespec="seconds"), "timeZone": tz, **({"date": None} if patch else {})}
        end = w.end_local or (w.start_local + timedelta(hours=1))
        body["end"] = {"dateTime": end.replace(tzinfo=None).isoformat(timespec="seconds"), "timeZone": tz, **({"date": None} if patch else {})}
    if w.attendees is not None:
        body["attendees"] = [{"email": e} for e in w.attendees]
    if w.reminders is not None:
        body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in w.reminders[:5]]}
    if w.recurrence:
        body["recurrence"] = w.recurrence
    if w.add_meet:
        body["conferenceData"] = {"createRequest": {"requestId": hashlib.sha256(repr(body).encode()).hexdigest()[:32], "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    return body


class TokenSource(Protocol):
    async def access_token(self, account: AccountRef, *, force_refresh: bool = False) -> str: ...


class GoogleCalendarClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient, tokens: TokenSource) -> None:
        self._s = settings
        self._http = http
        self._tokens = tokens

    @staticmethod
    def _json(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    async def _token(self, account: AccountRef, refresh: bool) -> str:
        try:
            return await self._tokens.access_token(account, force_refresh=refresh)
        except EmailReauthRequiredError:
            raise CalendarReauthRequiredError() from None
        except EmailProviderUnavailableError:
            raise CalendarUnavailableError() from None

    async def _request(self, account: AccountRef, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None,
                       retries: int = 0, write: bool = False, conflict_ok: bool = False) -> httpx.Response:
        refreshed = False
        attempt = 0
        while True:
            token = await self._token(account, refreshed)
            try:
                resp = await self._http.request(method, f"{API}{path}", params=params, json=json, headers={"Authorization": f"Bearer {token}"},
                                                timeout=self._s.email_http_timeout_seconds)
            except httpx.HTTPError as exc:
                if write:
                    raise CalendarWriteUnknownError() from exc
                if attempt < retries:
                    attempt += 1
                    await asyncio.sleep(0.2 * attempt)
                    continue
                raise CalendarUnavailableError() from exc
            if resp.status_code == 401:
                if not refreshed:
                    refreshed = True
                    continue
                raise CalendarReauthRequiredError()
            if resp.status_code >= 500:
                if write:
                    raise CalendarWriteUnknownError()
                if attempt < retries:
                    attempt += 1
                    await asyncio.sleep(0.2 * attempt)
                    continue
                raise CalendarUnavailableError()
            if resp.status_code == 429:
                raise CalendarRateLimitedError()
            if resp.status_code == 403:
                errors = self._json(resp).get("error", {})
                reason = " ".join(str(e.get("reason", "")) for e in (errors.get("errors", []) if isinstance(errors, dict) else []) if isinstance(e, dict)).lower()
                if "ratelimit" in reason or "quota" in reason:
                    raise CalendarRateLimitedError()
                if "accessnotconfigured" in reason or "disabled" in reason:
                    raise CalendarUnavailableError("The Google Calendar API is not enabled for this app's Google Cloud project. Enable it, then try again.")
                if "forbidden" in reason or "requiredaccesslevel" in reason:
                    raise CalendarScopeError("You don't have permission to change events in that calendar.")
                raise CalendarScopeError()
            if resp.status_code in (404, 410):
                raise RecordNotFoundError("That calendar event was not found. It may have been deleted.")
            if resp.status_code == 409 and conflict_ok:
                return resp
            if resp.status_code >= 400:
                message = (self._json(resp).get("error") or {}).get("message") if isinstance(self._json(resp).get("error"), dict) else None
                raise CalendarUnavailableError(f"Google Calendar rejected that request{': ' + str(message)[:200] if message else '.'}")
            return resp

    # ------------------------------------------------------------------ reads
    async def calendars(self, account: AccountRef) -> list[CalendarInfo]:
        out: list[CalendarInfo] = []
        token: str | None = None
        for _ in range(5):
            data = self._json(await self._request(account, "GET", "/users/me/calendarList", params={"maxResults": 250, **({"pageToken": token} if token else {})},
                                                  retries=2))
            out += [parse_calendar(c) for c in data.get("items", []) if isinstance(c, dict) and c.get("id") and not c.get("deleted")]
            token = data.get("nextPageToken")
            if not token:
                break
        return out

    async def events(self, account: AccountRef, calendar_id: str, time_min: datetime, time_max: datetime, *, query: str | None = None,
                     limit: int = MAX_EVENTS_PER_CALENDAR) -> list[Event]:
        params: dict[str, Any] = {"timeMin": time_min.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                                  "timeMax": time_max.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                                  "singleEvents": "true", "orderBy": "startTime", "maxResults": min(limit, 250), "showDeleted": "false"}
        if query:
            params["q"] = query
        out: list[Event] = []
        token: str | None = None
        while len(out) < limit:
            data = self._json(await self._request(account, "GET", f"/calendars/{quote(calendar_id, safe='')}/events",
                                                  params={**params, **({"pageToken": token} if token else {})}, retries=2))
            out += [parse_event(e, calendar_id) for e in data.get("items", []) if isinstance(e, dict) and e.get("id") and e.get("status") != "cancelled"]
            token = data.get("nextPageToken")
            if not token:
                break
        return out[:limit]

    async def get_event(self, account: AccountRef, calendar_id: str, event_id: str) -> Event:
        raw = self._json(await self._request(account, "GET", f"/calendars/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}", retries=2))
        if raw.get("status") == "cancelled":
            raise RecordNotFoundError("That calendar event was cancelled.")
        return parse_event(raw, calendar_id)

    async def free_busy(self, account: AccountRef, calendar_ids: list[str], time_min: datetime, time_max: datetime) -> list[tuple[datetime, datetime]]:
        body = {"timeMin": time_min.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "timeMax": time_max.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "items": [{"id": c} for c in calendar_ids[:50]]}
        data = self._json(await self._request(account, "POST", "/freeBusy", json=body, retries=2))
        busy: list[tuple[datetime, datetime]] = []
        for cal in (data.get("calendars") or {}).values():
            for b in (cal or {}).get("busy", []) or []:
                s, e = _dt(b.get("start")), _dt(b.get("end"))
                if s and e:
                    busy.append((s, e))
        return sorted(busy)

    # ------------------------------------------------------------------ writes
    async def insert_event(self, account: AccountRef, calendar_id: str, write: EventWrite, *, event_id: str, notify: bool) -> Event:
        body = {**build_body(write, patch=False), "id": event_id}
        params = {"sendUpdates": "all" if notify else "none", **({"conferenceDataVersion": 1} if write.add_meet else {})}
        resp = await self._request(account, "POST", f"/calendars/{quote(calendar_id, safe='')}/events", params=params, json=body, write=True, conflict_ok=True)
        if resp.status_code == 409:  # this exact request already created the event (a retry): return it, never a duplicate
            return await self.get_event(account, calendar_id, event_id)
        return parse_event(self._json(resp), calendar_id)

    async def patch_event(self, account: AccountRef, calendar_id: str, event_id: str, write: EventWrite, *, notify: bool) -> Event:
        params = {"sendUpdates": "all" if notify else "none", **({"conferenceDataVersion": 1} if write.add_meet else {})}
        resp = await self._request(account, "PATCH", f"/calendars/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}", params=params,
                                   json=build_body(write, patch=True), write=True)
        return parse_event(self._json(resp), calendar_id)

    async def delete_event(self, account: AccountRef, calendar_id: str, event_id: str, *, notify: bool) -> None:
        try:
            await self._request(account, "DELETE", f"/calendars/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}",
                                params={"sendUpdates": "all" if notify else "none"}, write=True)
        except RecordNotFoundError:
            return  # already gone (a retry, or deleted elsewhere): the goal is reached

"""An in-memory Google Calendar for tests. It stores events as Google's JSON and goes through the REAL `build_body` / `parse_event` code, so tests see
exactly what would be sent to and read from Google. No real calendar is ever touched by any test."""
from datetime import datetime, timedelta, timezone
from typing import Any

from app.calendar.google import CalendarInfo, Event, EventWrite, build_body, parse_calendar, parse_event
from app.core.errors import RecordNotFoundError
from app.mail.providers.base import AccountRef


def _start_utc(raw: dict[str, Any]) -> tuple[datetime, datetime]:
    s, e = raw["start"], raw["end"]
    if s.get("date"):
        return (datetime.fromisoformat(s["date"]).replace(tzinfo=timezone.utc), datetime.fromisoformat(e["date"]).replace(tzinfo=timezone.utc))
    from zoneinfo import ZoneInfo

    def at(d: dict[str, Any]) -> datetime:
        v = datetime.fromisoformat(d["dateTime"].replace("Z", "+00:00"))
        return (v if v.tzinfo else v.replace(tzinfo=ZoneInfo(d.get("timeZone") or "UTC"))).astimezone(timezone.utc)
    return at(s), at(e)


class FakeCalendar:
    def __init__(self) -> None:
        self.cals: list[dict[str, Any]] = [
            {"id": "me@example.com", "summary": "me@example.com", "primary": True, "backgroundColor": "#039be5", "accessRole": "owner", "timeZone": "Asia/Kolkata"},
            {"id": "work@group.calendar.google.com", "summary": "Work", "backgroundColor": "#33b679", "accessRole": "writer"},
            {"id": "en.indian#holiday@group.v.calendar.google.com", "summary": "Holidays in India", "backgroundColor": "#0b8043", "accessRole": "reader"},
        ]
        self.store: dict[tuple[str, str], dict[str, Any]] = {}
        self.calls: list[tuple] = []
        self.fail: Exception | None = None
        self._n = 0

    # ---- test helpers
    def add(self, cal: str, eid: str, title: str, start: str, end: str, *, tz: str = "Asia/Kolkata", attendees: list[str] | None = None, **extra: Any) -> None:
        is_date = "T" not in start
        self.store[(cal, eid)] = {"id": eid, "summary": title, "status": "confirmed",
                                   "start": {"date": start} if is_date else {"dateTime": start, "timeZone": tz},
                                   "end": {"date": end} if is_date else {"dateTime": end, "timeZone": tz},
                                   "attendees": [{"email": a} for a in attendees or []], "organizer": {"email": "me@example.com", "self": True}, **extra}

    def _check(self, *call: Any) -> None:
        self.calls.append(call)
        if self.fail:
            raise self.fail

    # ---- the GoogleCalendarClient contract
    async def calendars(self, account: AccountRef) -> list[CalendarInfo]:
        self._check("calendars", account.email)
        return [parse_calendar(c) for c in self.cals]

    async def events(self, account: AccountRef, calendar_id: str, time_min: datetime, time_max: datetime, *, query: str | None = None, limit: int = 250) -> list[Event]:
        self._check("events", calendar_id, time_min, time_max, query)
        out = []
        for (cal, _), raw in self.store.items():
            if cal != calendar_id:
                continue
            s, e = _start_utc(raw)
            if e <= time_min or s >= time_max:
                continue
            if query and query.lower() not in (raw.get("summary", "") + " " + raw.get("description", "")).lower():
                continue
            out.append(parse_event(raw, cal))
        return sorted(out, key=lambda ev: ev.start or datetime.combine(ev.start_date, datetime.min.time()).replace(tzinfo=timezone.utc))[:limit]

    async def get_event(self, account: AccountRef, calendar_id: str, event_id: str) -> Event:
        self._check("get", calendar_id, event_id)
        raw = self.store.get((calendar_id, event_id))
        if raw is None:
            raise RecordNotFoundError("That calendar event was not found. It may have been deleted.")
        return parse_event(raw, calendar_id)

    async def free_busy(self, account: AccountRef, calendar_ids: list[str], time_min: datetime, time_max: datetime) -> list[tuple[datetime, datetime]]:
        self._check("freebusy", tuple(calendar_ids))
        busy = []
        for (cal, _), raw in self.store.items():
            if cal in calendar_ids and raw.get("transparency") != "transparent":
                s, e = _start_utc(raw)
                if e > time_min and s < time_max:
                    busy.append((max(s, time_min), min(e, time_max)))
        return sorted(busy)

    async def insert_event(self, account: AccountRef, calendar_id: str, write: EventWrite, *, event_id: str, notify: bool) -> Event:
        self._check("insert", calendar_id, event_id, notify)
        if (calendar_id, event_id) in self.store:  # Google answers 409 for a known id: the client returns the existing event
            return parse_event(self.store[(calendar_id, event_id)], calendar_id)
        body = build_body(write, patch=False)
        raw = {**body, "id": event_id, "status": "confirmed", "organizer": {"email": account.email, "self": True},
               "htmlLink": f"https://calendar.google.com/event?eid={event_id}"}
        if write.add_meet:
            raw["hangoutLink"] = "https://meet.google.com/abc-defg-hij"
        self.last_body = body
        self.store[(calendar_id, event_id)] = raw
        return parse_event(raw, calendar_id)

    async def patch_event(self, account: AccountRef, calendar_id: str, event_id: str, write: EventWrite, *, notify: bool) -> Event:
        self._check("patch", calendar_id, event_id, notify)
        raw = self.store.get((calendar_id, event_id))
        if raw is None:
            raise RecordNotFoundError("That calendar event was not found. It may have been deleted.")
        body = build_body(write, patch=True)
        self.last_body = body
        for k, v in body.items():
            if isinstance(v, dict) and k in ("start", "end"):
                raw[k] = {kk: vv for kk, vv in v.items() if vv is not None}
            else:
                raw[k] = v
        return parse_event(raw, calendar_id)

    async def delete_event(self, account: AccountRef, calendar_id: str, event_id: str, *, notify: bool) -> None:
        self._check("delete", calendar_id, event_id, notify)
        self.store.pop((calendar_id, event_id), None)


def tomorrow(days: int = 1) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).date().isoformat()

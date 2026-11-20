"""Time-zone-correct date parsing and recurrence.

Recurring reminders are defined by *local wall-clock time* in the user's IANA zone ("every Sunday at 20:00 Asia/Kolkata"),
and each occurrence is converted to UTC individually. That keeps 20:00 meaning 20:00 across daylight-saving changes.
Local times that do not exist (spring-forward gap) move forward to the first valid instant; ambiguous times (fall-back)
use their first occurrence.
"""
import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
Frequency = Literal["once", "daily", "weekly", "monthly"]
WEEKDAYS = {name: i for i, names in enumerate([("mon", "monday"), ("tue", "tues", "tuesday"), ("wed", "wednesday"),
                                               ("thu", "thur", "thurs", "thursday"), ("fri", "friday"),
                                               ("sat", "saturday"), ("sun", "sunday")]) for name in names}
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def get_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(f"unknown timezone '{name}'") from exc


def parse_weekday(value: str) -> int:
    key = value.strip().lower()
    if key not in WEEKDAYS:
        raise ValueError("day must be a weekday name such as 'Sunday'")
    return WEEKDAYS[key]


def parse_clock(value: str) -> time:
    try:
        hour, minute = value.strip().split(":")
        return time(int(hour), int(minute))
    except (ValueError, TypeError) as exc:
        raise ValueError("time must look like HH:MM (24-hour)") from exc


def validate_when(value: str) -> str:
    """Accepts an ISO-8601 date or date-time (offset optional). Returns the trimmed string."""
    text = value.strip()
    try:
        datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("must be an ISO-8601 date or date-time, e.g. 2026-11-21 or 2026-11-21T20:00") from exc
    return text


def local_to_utc(naive: datetime, zone: ZoneInfo) -> datetime:
    """Interpret a naive local time in `zone`; shift forward over a spring-forward gap."""
    # For a nonexistent wall time, zoneinfo (fold=0) applies the pre-gap offset, so the UTC instant is the one
    # that falls just after the gap; for an ambiguous time fold=0 selects the first occurrence.
    return naive.replace(tzinfo=zone, fold=0).astimezone(UTC)


def parse_when(value: str, zone: ZoneInfo, *, date_only_time: time = time(23, 59)) -> tuple[datetime, bool]:
    """ISO string -> (UTC datetime, was_date_only). Naive values are read in the user's zone; a bare date means
    `date_only_time` (end of day by default, which is the natural meaning of a due date)."""
    text = validate_when(value)
    parsed = datetime.fromisoformat(text)
    date_only = "T" not in text and " " not in text
    if date_only:
        parsed = datetime.combine(parsed.date(), date_only_time)
    if parsed.tzinfo is None:
        return local_to_utc(parsed, zone), date_only
    return parsed.astimezone(UTC), date_only


@dataclass(frozen=True)
class Rule:
    frequency: Frequency
    at_time: time | None = None
    weekday: int | None = None  # 0 = Monday
    day_of_month: int | None = None


def _matches(rule: Rule, day: date) -> bool:
    if rule.frequency == "daily":
        return True
    if rule.frequency == "weekly":
        return day.weekday() == rule.weekday
    if rule.frequency == "monthly":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.day == min(rule.day_of_month or 1, last)  # "the 31st" runs on the last day of short months
    return False


def next_occurrence(rule: Rule, zone: ZoneInfo, after: datetime) -> datetime | None:
    """First occurrence strictly after `after` (UTC), or None for one-time rules (handled by the caller)."""
    if rule.frequency == "once" or rule.at_time is None:
        return None
    start = after.astimezone(zone).date()
    for offset in range(0, 400):
        day = start + timedelta(days=offset)
        if _matches(rule, day):
            candidate = local_to_utc(datetime.combine(day, rule.at_time), zone)
            if candidate > after:
                return candidate
    return None

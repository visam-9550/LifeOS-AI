"""Calendar periods in the user's local time (shared by budgets, reports and analytics)."""
from dataclasses import dataclass
from datetime import date, timedelta

from app.utils.recurrence import get_zone
from app.utils.time import utcnow


def local_today(tz: str) -> date:
    return utcnow().astimezone(get_zone(tz)).date()


def period_bounds(period: str, today: date) -> tuple[date, date]:
    """Inclusive local-date range of the period containing `today`.
    Weeks run Monday to Sunday; 'yearly' is the calendar year."""
    if period == "daily":
        return today, today
    if period == "weekly":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if period == "yearly":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    first = today.replace(day=1)
    next_month = (first + timedelta(days=32)).replace(day=1)
    return first, next_month - timedelta(days=1)


def previous_bounds(period: str, start: date) -> tuple[date, date]:
    """The period immediately before the one that begins on `start`."""
    return period_bounds(period, start - timedelta(days=1))


def last_periods(period: str, today: date, count: int) -> list[tuple[date, date]]:
    """The current period and the `count - 1` before it, oldest first."""
    bounds = [period_bounds(period, today)]
    for _ in range(count - 1):
        bounds.append(previous_bounds(period, bounds[-1][0]))
    return list(reversed(bounds))


def fmt_date(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


@dataclass(frozen=True)
class PeriodWindow:
    kind: str  # today | week | month | year | last_week | last_month | last_year | custom
    label: str
    start: date
    end: date
    in_progress: bool
    elapsed_days: int  # days of the period that have happened so far (0 if it has not started)
    total_days: int
    base: str  # daily | weekly | monthly | yearly | custom: which calendar unit it is made of

    def previous(self) -> tuple[date, date]:
        """The comparison window: the previous calendar unit, or the same number of days before a custom range."""
        if self.base == "custom":
            span = (self.end - self.start).days + 1
            return self.start - timedelta(days=span), self.start - timedelta(days=1)
        return previous_bounds(self.base, self.start)

    def comparison(self) -> tuple[date, date, str]:
        """(start, end, basis). An in-progress month/week/year is compared with the same number of days of the previous
        one, so a half-finished period is not measured against a complete one."""
        start, end = self.previous()
        if self.in_progress and self.base != "custom" and self.elapsed_days < self.total_days:
            return start, min(end, start + timedelta(days=self.elapsed_days - 1)), "same_elapsed_days"
        return start, end, "full_period"


_BASE = {"today": "daily", "week": "weekly", "last_week": "weekly", "month": "monthly", "last_month": "monthly",
         "year": "yearly", "last_year": "yearly", "custom": "custom"}


def resolve_period(kind: str, today: date, start: date | None = None, end: date | None = None) -> PeriodWindow:
    base = _BASE[kind]
    if kind == "custom":
        assert start is not None and end is not None
        label = f"{fmt_date(start)} to {fmt_date(end)}"
    else:
        anchor = today
        if kind.startswith("last_"):
            anchor = period_bounds(base, today)[0] - timedelta(days=1)
        start, end = period_bounds(base, anchor)
        label = {"today": f"today ({fmt_date(today)})", "week": f"the week of {fmt_date(start)}",
                 "last_week": f"the week of {fmt_date(start)}", "month": f"{start:%B %Y}", "last_month": f"{start:%B %Y}",
                 "year": f"{start.year}", "last_year": f"{start.year}"}[kind]
    elapsed = 0 if today < start else (min(today, end) - start).days + 1
    return PeriodWindow(kind, label, start, end, start <= today <= end, elapsed, (end - start).days + 1, base)

"""Calendar periods in the user's local time (shared by budgets, reports and analytics)."""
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

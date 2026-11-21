"""Named periods resolved to concrete local-date windows (today is Saturday 21 Nov 2026 in these tests)."""
from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas.analytics import PeriodIn
from app.utils.periods import last_periods, period_bounds, resolve_period

TODAY = date(2026, 11, 21)  # a Saturday


def window(kind, **kw):
    return resolve_period(kind, TODAY, kw.get("start"), kw.get("end"))


@pytest.mark.parametrize("kind,start,end,elapsed,total,in_progress,label", [
    ("today", date(2026, 11, 21), date(2026, 11, 21), 1, 1, True, "today (21 Nov 2026)"),
    ("week", date(2026, 11, 16), date(2026, 11, 22), 6, 7, True, "the week of 16 Nov 2026"),
    ("last_week", date(2026, 11, 9), date(2026, 11, 15), 7, 7, False, "the week of 9 Nov 2026"),
    ("month", date(2026, 11, 1), date(2026, 11, 30), 21, 30, True, "November 2026"),
    ("last_month", date(2026, 10, 1), date(2026, 10, 31), 31, 31, False, "October 2026"),
    ("year", date(2026, 1, 1), date(2026, 12, 31), 325, 365, True, "2026"),
    ("last_year", date(2025, 1, 1), date(2025, 12, 31), 365, 365, False, "2025"),
])
def test_named_periods(kind, start, end, elapsed, total, in_progress, label):
    w = window(kind)
    assert (w.start, w.end, w.elapsed_days, w.total_days, w.in_progress, w.label) == (start, end, elapsed, total, in_progress, label)


def test_previous_windows_follow_the_calendar_unit():
    assert window("month").previous() == (date(2026, 10, 1), date(2026, 10, 31))
    assert window("last_month").previous() == (date(2026, 9, 1), date(2026, 9, 30))
    assert window("week").previous() == (date(2026, 11, 9), date(2026, 11, 15))
    assert window("year").previous() == (date(2025, 1, 1), date(2025, 12, 31))
    assert window("today").previous() == (date(2026, 11, 20), date(2026, 11, 20))


def test_custom_windows_compare_with_the_same_number_of_days_before():
    w = window("custom", start=date(2026, 11, 10), end=date(2026, 11, 20))
    assert (w.total_days, w.in_progress, w.label) == (11, False, "10 Nov 2026 to 20 Nov 2026")
    assert w.previous() == (date(2026, 10, 30), date(2026, 11, 9))


def test_a_period_that_has_not_started_has_no_elapsed_days():
    w = window("custom", start=date(2026, 12, 1), end=date(2026, 12, 10))
    assert (w.elapsed_days, w.in_progress) == (0, False)


@pytest.mark.parametrize("today,total", [(date(2028, 2, 10), 29), (date(2027, 2, 10), 28), (date(2026, 12, 31), 31)])
def test_month_lengths_including_leap_years_and_year_end(today, total):
    start, end = period_bounds("monthly", today)
    assert (end - start).days + 1 == total and start.day == 1


def test_last_periods_are_oldest_first_and_contiguous():
    spans = last_periods("monthly", TODAY, 4)
    assert [s.isoformat() for s, _ in spans] == ["2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01"]
    assert all((nxt[0] - prev[1]).days == 1 for prev, nxt in zip(spans, spans[1:]))


def test_period_input_validation():
    assert PeriodIn().period == "month"
    assert PeriodIn(from_date="2026-11-01", to_date="2026-11-10").period == "custom"  # dates imply a custom range
    for bad in (dict(period="custom"), dict(from_date="2026-11-01"), dict(to_date="2026-11-01"),
                dict(from_date="2026-11-10", to_date="2026-11-01"), dict(from_date="2015-01-01", to_date="2026-11-01"),
                dict(period="fortnight")):
        with pytest.raises(ValidationError):
            PeriodIn(**bad)

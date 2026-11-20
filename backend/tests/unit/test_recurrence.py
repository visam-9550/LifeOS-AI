"""Time-zone and recurrence correctness (including daylight-saving transitions) and exact money handling."""
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128
from pydantic import BaseModel, ValidationError

from app.utils.money import Money, from_db, to_db
from app.utils.recurrence import (Rule, get_zone, local_to_utc, next_occurrence, parse_clock, parse_weekday, parse_when,
                                  validate_when)

UTC = timezone.utc
IST, NY = get_zone("Asia/Kolkata"), get_zone("America/New_York")


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_weekly_reminder_uses_the_users_local_time():
    rule = Rule("weekly", time(20, 0), weekday=6)  # every Sunday 20:00
    nxt = next_occurrence(rule, IST, utc(2026, 11, 20, 12, 0))  # a Friday
    assert nxt == utc(2026, 11, 22, 14, 30) and nxt.astimezone(IST).strftime("%a %H:%M") == "Sun 20:00"


def test_next_occurrence_is_strictly_after_now_and_rolls_to_next_week():
    rule = Rule("weekly", time(20, 0), weekday=6)
    exactly = utc(2026, 11, 22, 14, 30)
    assert next_occurrence(rule, IST, exactly) == utc(2026, 11, 29, 14, 30)


def test_daily_wall_clock_time_survives_the_spring_forward_change():
    rule = Rule("daily", time(20, 0))
    before = next_occurrence(rule, NY, utc(2026, 3, 7, 12, 0))  # Mar 7 20:00 EST = 01:00 UTC Mar 8
    after = next_occurrence(rule, NY, before)  # Mar 8 20:00 EDT = 00:00 UTC Mar 9
    assert before == utc(2026, 3, 8, 1, 0) and after == utc(2026, 3, 9, 0, 0)
    assert after - before == timedelta(hours=23)  # the local clock stayed at 20:00, the UTC gap shrank
    assert before.astimezone(NY).hour == after.astimezone(NY).hour == 20


def test_daily_wall_clock_time_survives_the_fall_back_change():
    rule = Rule("daily", time(20, 0))
    before = next_occurrence(rule, NY, utc(2026, 10, 31, 12, 0))  # Oct 31 20:00 EDT
    after = next_occurrence(rule, NY, before)  # Nov 1 20:00 EST (clocks went back that night)
    assert after - before == timedelta(hours=25) and after.astimezone(NY).hour == 20


def test_nonexistent_local_time_moves_forward_instead_of_failing():
    moment = local_to_utc(datetime(2026, 3, 8, 2, 30), NY)  # 02:30 does not exist on spring-forward day
    assert moment.astimezone(NY).strftime("%H:%M") == "03:30"


def test_ambiguous_local_time_uses_the_first_occurrence():
    moment = local_to_utc(datetime(2026, 11, 1, 1, 30), NY)  # 01:30 happens twice; first one is still EDT
    assert moment == utc(2026, 11, 1, 5, 30)


def test_monthly_day_31_runs_on_the_last_day_of_short_months():
    rule = Rule("monthly", time(9, 0), day_of_month=31)
    assert next_occurrence(rule, IST, utc(2027, 2, 1, 0, 0)).astimezone(IST).date().isoformat() == "2027-02-28"
    assert next_occurrence(rule, IST, utc(2026, 11, 1, 0, 0)).astimezone(IST).date().isoformat() == "2026-11-30"


def test_one_time_rules_have_no_recurrence():
    assert next_occurrence(Rule("once"), IST, utc(2026, 1, 1, 0, 0)) is None


def test_parse_when_interprets_naive_values_in_the_users_zone():
    moment, date_only = parse_when("2026-12-01T20:00", IST)
    assert moment == utc(2026, 12, 1, 14, 30) and not date_only
    moment, date_only = parse_when("2026-12-01", IST)  # a bare date means end of that local day
    assert date_only and moment.astimezone(IST).strftime("%H:%M") == "23:59"
    explicit, _ = parse_when("2026-12-01T10:00:00Z", IST)  # an explicit offset is respected
    assert explicit == utc(2026, 12, 1, 10, 0)


@pytest.mark.parametrize("bad", ["tomorrow", "2026-13-45", "", "next friday at 5"])
def test_validate_when_rejects_non_iso_input(bad):
    with pytest.raises(ValueError):
        validate_when(bad)


def test_weekday_and_clock_parsing():
    assert parse_weekday(" Sunday ") == 6 and parse_weekday("mon") == 0 and parse_weekday("THU") == 3
    with pytest.raises(ValueError):
        parse_weekday("someday")
    assert parse_clock("08:05") == time(8, 5)
    for bad in ("25:00", "8pm", "12:60", ""):
        with pytest.raises(ValueError):
            parse_clock(bad)


def test_unknown_timezone_is_rejected():
    with pytest.raises(ValueError):
        get_zone("Mars/Olympus")


# ---------------------------------------------------------------- money
class _Amount(BaseModel):
    amount: Money


def test_money_is_exact_and_rejects_excess_precision_and_bad_values():
    assert _Amount(amount="19.99").amount == Decimal("19.99")
    assert _Amount(amount=Decimal("0.10")).amount + _Amount(amount=Decimal("0.20")).amount == Decimal("0.30")
    for bad in (0, -1, "1.234", "abc", float("nan"), float("inf"), 0.123):
        with pytest.raises(ValidationError):
            _Amount(amount=bad)


def test_json_numbers_use_their_shortest_decimal_text_not_the_binary_expansion():
    assert _Amount(amount=0.1).amount == Decimal("0.1")  # not 0.1000000000000000055511151231257827...
    assert _Amount(amount=500.5).amount == Decimal("500.5")
    assert _Amount(amount=0.1).amount + _Amount(amount=0.2).amount == Decimal("0.3")


def test_decimal128_round_trip_is_lossless():
    stored = to_db(Decimal("12345.67"))
    assert isinstance(stored, Decimal128) and from_db(stored) == Decimal("12345.67")
    assert _Amount(amount=stored).amount == Decimal("12345.67")  # read back from MongoDB

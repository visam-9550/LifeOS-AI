"""The planner's draft schema must accept the shapes models really send for `fields` (they caused 502 invalid_llm_output)."""
import pytest

from app.schemas.execution import PlanDraft


def _fields(raw):
    draft = PlanDraft.model_validate({"steps": [{"ref": "s1", "agent": "FINANCE", "action": "GET_SPENDING_SUMMARY", "fields": raw}]})
    return [(f.name, f.value) for f in draft.steps[0].fields]


@pytest.mark.parametrize("raw,expected", [
    ([{"name": "period", "value": "this month"}], [("period", "this month")]),  # the documented shape
    ({"period": "this month"}, [("period", "this month")]),  # a plain dict
    ({}, []),  # empty dict: no inputs
    (None, []),
    ([{"period": "this month"}], [("period", "this month")]),  # one-key dict per item
    ([{"name": "amount", "value": 250}], [("amount", "250")]),  # numbers become text
    ([{"name": "x"}, {"value": "y"}, "junk", {"name": "ok", "value": "1"}], [("ok", "1")]),  # unreadable items are dropped, not fatal
    ([{"name": "nested", "value": {"a": 1}}], []),  # structures are never guessed at
])
def test_fields_shapes_models_send_are_accepted(raw, expected):
    assert _fields(raw) == expected


def test_fields_are_capped():
    assert len(_fields([{"name": f"n{i}", "value": "v"} for i in range(80)])) == 30


# ---------------------------------------------------------------- natural period phrases ("this month") must not fail validation
@pytest.mark.parametrize("phrase,expected", [("this month", "month"), ("Last Month", "last_month"), ("last-week", "last_week"), ("month", "month"),
                                              ("This year", "year"), ("today", "today")])
def test_analytics_period_phrases(phrase, expected):
    from app.schemas.analytics import SummaryIn
    assert SummaryIn(period=phrase).period == expected


@pytest.mark.parametrize("phrase,expected", [("this month", "monthly"), ("Weekly", "weekly"), ("month", "monthly"), ("daily", "daily")])
def test_report_period_phrases(phrase, expected):
    from app.schemas.finance import ReportIn
    assert ReportIn(period=phrase).period == expected


def test_a_nonsense_period_is_still_rejected():
    from pydantic import ValidationError
    from app.schemas.analytics import SummaryIn
    with pytest.raises(ValidationError):
        SummaryIn(period="whenever")

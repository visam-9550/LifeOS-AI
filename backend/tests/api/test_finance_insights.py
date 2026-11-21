"""Module 3 Phase 6: insights. Numbers come from deterministic detectors; the clock is frozen at Saturday 21 Nov 2026."""
from datetime import datetime, timezone

import pytest

from app.schemas.intent import Intent
from app.services import insights_service
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_tools import step

TX = "/api/v1/finance/transactions"
IN = "/api/v1/finance/analytics/insights"
NOW = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    import app.utils.periods as periods
    monkeypatch.setattr(periods, "utcnow", lambda: NOW)


async def tx(authed, amount, category, on, *, kind="expense", **extra):
    r = await authed.post(f"{TX}?kind={kind}", json={"amount": amount, "currency": "INR", "category": category, "date": on,
                                                      "allow_duplicate": True, **extra})
    assert r.status_code == 201, r.text


async def many(authed, category, amounts, days, month, kind="expense"):
    for amount, day in zip(amounts, days):
        await tx(authed, amount, category, f"{month}-{day:02d}", kind=kind)


async def insights(authed, **params):
    r = await authed.get(IN, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def of_type(body, kind):
    return [i for i in body["insights"] if i["type"] == kind]


async def seed_increase(authed):
    """November (21 days in): 7 expenses, 15,000.  October 1-21: 5 expenses, 8,000.  An Oct 28 purchase must not count."""
    await many(authed, "dining", ["2000", "2000", "2000"], [3, 8, 15], "2026-11")
    await many(authed, "groceries", ["1000", "1000", "1000"], [4, 9, 16], "2026-11")
    await tx(authed, "6000", "rent", "2026-11-01")
    await many(authed, "dining", ["1000", "1000"], [3, 10], "2026-10")
    await many(authed, "groceries", ["1500", "1500"], [4, 11], "2026-10")
    await tx(authed, "3000", "rent", "2026-10-01")
    await tx(authed, "9999", "dining", "2026-10-28")


# ---------------------------------------------------------------- spending change and category increase
async def test_spending_increase_is_reported_with_its_exact_basis(authed):
    await seed_increase(authed)
    body = await insights(authed)
    [change] = of_type(body, "spending_change")
    assert change["severity"] == "warning" and change["currency"] == "INR" and change["confidence"] == "medium"
    assert change["title"] == "Spending is up 87% compared with the same days of the previous period"
    assert change["summary"] == ("INR 15,000.00 spent in November 2026 versus INR 8,000.00 in the same days of the previous period (+87%).")
    assert change["supporting_data"] == {"current_expense": "15000.00", "previous_expense": "8000.00", "change_percent": 87,
                                         "current_transactions": 7, "previous_transactions": 5}  # the Oct 28 purchase is not in it
    assert "previous spending" in change["calculation"] and any("still in progress" in lim for lim in change["limitations"])
    assert body["period"] == {"label": "November 2026", "start": "2026-11-01", "end": "2026-11-30"}


async def test_only_meaningful_category_increases_are_reported(authed):
    await seed_increase(authed)
    [dining] = of_type(await insights(authed), "category_increase")  # rent doubled too, but it has only one transaction
    assert dining["supporting_data"] == {"category": "dining", "current": "6000.00", "previous": "2000.00", "increase": "4000.00",
                                         "change_percent": 200, "current_transactions": 3, "previous_transactions": 2}
    assert dining["severity"] == "notice" and dining["confidence"] == "low"  # backed by only 2-3 transactions: honest about it
    assert dining["title"] == "Dining spending increased by 200%"


async def test_a_decrease_is_good_news_not_an_alert(authed):
    await many(authed, "dining", ["500", "500", "500"], [3, 8, 15], "2026-11")
    await many(authed, "dining", ["1000", "1000", "1000"], [3, 8, 15], "2026-10")
    [change] = of_type(await insights(authed), "spending_change")
    assert change["severity"] == "info" and change["title"].startswith("Spending is down 50%")


async def test_small_changes_are_not_reported(authed):
    await many(authed, "dining", ["1000", "1000", "1000"], [3, 8, 15], "2026-11")
    await many(authed, "dining", ["900", "900", "900"], [3, 8, 15], "2026-10")  # +11%
    body = await insights(authed)
    assert of_type(body, "spending_change") == [] and "Nothing unusual stood out" in " ".join(body["notes"])


async def test_thin_data_produces_no_trend_and_says_why(authed):
    await many(authed, "dining", ["2000", "2000"], [3, 8], "2026-11")  # two expenses each: not enough to call anything a trend
    await many(authed, "dining", ["500", "500"], [3, 8], "2026-10")
    body = await insights(authed)
    assert body["insights"] == [] and any("at least 3 expenses in both periods" in n for n in body["notes"])


async def test_no_records_at_all_means_no_insights(authed):
    body = await insights(authed)
    assert body["insights"] == [] and body["notes"] == ["You have not recorded any transactions yet, so there are no insights."]


async def test_insights_are_stored_once_and_regenerating_updates_them(authed, db):
    await seed_increase(authed)
    first = await insights(authed)
    second = await insights(authed)
    assert [i["id"] for i in first["insights"]] == [i["id"] for i in second["insights"]]
    assert await db.financial_insights.count_documents({}) == 2  # a repeated request never piles up duplicates
    await tx(authed, "2000", "dining", "2026-11-18")
    third = await insights(authed)
    [change] = of_type(third, "spending_change")
    assert change["id"] == of_type(first, "spending_change")[0]["id"] and change["supporting_data"]["current_expense"] == "17000.00"


# ---------------------------------------------------------------- unusual categories
async def test_a_category_far_above_its_three_month_average_is_flagged(authed):
    for month in ("2026-08", "2026-09", "2026-10"):
        await many(authed, "dining", ["400", "300", "300"], [5, 10, 15], month)  # 1,000 a month
    await many(authed, "dining", ["700", "700", "600"], [3, 8, 15], "2026-11")  # 2,000 so far
    [unusual] = of_type(await insights(authed), "unusual_category")
    assert unusual["supporting_data"] == {"category": "dining", "current": "2000.00", "three_month_average": "1000.00", "current_transactions": 3}
    assert unusual["title"] == "Dining is unusually high" and any("one-off" in lim for lim in unusual["limitations"])


async def test_a_category_near_its_average_is_not_flagged_and_short_history_is_explained(authed):
    for month in ("2026-08", "2026-09", "2026-10"):
        await many(authed, "dining", ["400", "300", "300"], [5, 10, 15], month)
    await many(authed, "dining", ["500", "450", "450"], [3, 8, 15], "2026-11")  # 1,400 < 1.5 x 1,000
    assert of_type(await insights(authed), "unusual_category") == []


async def test_unusual_needs_three_earlier_months(authed):
    for month in ("2026-09", "2026-10"):
        await many(authed, "dining", ["400", "300", "300"], [5, 10, 15], month)
    await many(authed, "dining", ["900", "900", "900"], [3, 8, 15], "2026-11")
    body = await insights(authed)
    assert of_type(body, "unusual_category") == [] and any("three earlier months" in n for n in body["notes"])


# ---------------------------------------------------------------- budgets
async def test_budget_alerts_quote_the_exact_budget_figures(authed):
    await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "5000", "currency": "INR"})
    await many(authed, "groceries", ["2000", "1200", "1000"], [3, 9, 15], "2026-11")  # 4,200 = 84%
    [alert] = of_type(await insights(authed), "budget_alert")
    assert (alert["severity"], alert["title"]) == ("notice", "Groceries monthly budget: 80% used")
    assert alert["summary"] == "80% of the groceries monthly budget has been used (INR 4,200.00 of INR 5,000.00)."
    assert (alert["supporting_data"]["spent"], alert["supporting_data"]["percent_used"], alert["supporting_data"]["remaining"]) == ("4200.00", 84, "800.00")
    await tx(authed, "1000", "groceries", "2026-11-17")
    [over] = of_type(await insights(authed), "budget_alert")
    assert (over["severity"], over["title"]) == ("warning", "Groceries monthly budget: over budget") and over["id"] == alert["id"]


async def test_budget_and_goal_findings_describe_now_so_last_month_leaves_them_out(authed):
    await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "1000", "currency": "INR"})
    await authed.post("/api/v1/finance/goals", json={"name": "Old", "target_amount": "100", "currency": "INR", "target_date": "2026-11-01"})
    await many(authed, "groceries", ["2000", "1200", "1000"], [3, 9, 15], "2026-11")
    now = await insights(authed)
    assert of_type(now, "budget_alert") and of_type(now, "goal_overdue")
    last = await insights(authed, period="last_month")
    assert of_type(last, "budget_alert") == [] and of_type(last, "goal_overdue") == []


async def test_last_month_compares_with_the_month_before_it(authed):
    await many(authed, "dining", ["1000", "1000", "1000"], [3, 8, 15], "2026-09")
    await many(authed, "dining", ["1500", "1500", "1500", "1500"], [3, 8, 15, 25], "2026-10")  # full October is complete
    body = await insights(authed, period="last_month")
    [change] = of_type(body, "spending_change")
    assert body["period"]["label"] == "October 2026" and change["supporting_data"]["current_expense"] == "6000.00"
    assert change["supporting_data"]["previous_expense"] == "3000.00" and "+100%" in change["summary"]
    assert "still in progress" not in " ".join(change["limitations"])


# ---------------------------------------------------------------- recurring, cash flow
async def netflix(authed, months):
    for month in months:
        await authed.post(TX, json={"amount": "649", "currency": "INR", "category": "entertainment", "description": "Netflix",
                                    "date": f"{month}-05", "allow_duplicate": True})


async def test_recurring_payments_are_summarised_when_the_evidence_is_decent(authed):
    await netflix(authed, ["2026-08", "2026-09", "2026-10", "2026-11"])  # four payments: medium confidence
    [found] = of_type(await insights(authed), "recurring_payments")
    assert found["severity"] == "info" and found["currency"] == "INR"
    assert found["title"] == "1 recurring payment(s) detected, about INR 649.00 a month"
    assert found["supporting_data"]["monthly_total"] == "649.00" and found["supporting_data"]["items"][0]["description"] == "Netflix"
    assert any("unrecorded payments are not included" in lim for lim in found["limitations"])


async def test_a_weak_recurring_pattern_is_not_promoted_to_an_insight(authed):
    await netflix(authed, ["2026-09", "2026-10", "2026-11"])  # only three payments: low confidence
    assert of_type(await insights(authed), "recurring_payments") == []
    listed = (await authed.get("/api/v1/finance/analytics/recurring")).json()["items"]
    assert listed and listed[0]["confidence"] == "low"  # still visible to the user, just not asserted as a finding


async def test_spending_more_than_earning_three_months_running_is_a_warning(authed):
    for month in ("2026-08", "2026-09", "2026-10"):
        await tx(authed, "50000", "salary", f"{month}-01", kind="income")
        await many(authed, "rent", ["20000", "20000", "20000"], [2, 3, 4], month)
    [flag] = of_type(await insights(authed), "negative_cashflow")
    assert flag["severity"] == "warning" and flag["supporting_data"]["months"] == ["2026-08", "2026-09", "2026-10"]
    assert flag["supporting_data"]["net"] == ["-10000.00", "-10000.00", "-10000.00"]


@pytest.mark.parametrize("expenses,direction", [((9000, 8000, 7000), "improving"), ((7000, 8000, 9000), "declining")])
async def test_a_consistent_savings_rate_trend_is_reported(authed, expenses, direction):
    for month, spent in zip(("2026-08", "2026-09", "2026-10"), expenses):
        await tx(authed, "10000", "salary", f"{month}-01", kind="income")
        await many(authed, "rent", [str(spent - 2000), "1000", "1000"], [2, 3, 4], month)
    [trend] = of_type(await insights(authed), "savings_rate_trend")
    assert trend["title"] == f"Your savings rate is {direction}" and trend["severity"] == "info"
    rates = trend["supporting_data"]["savings_rate_percent"]
    assert rates == (["10.00", "20.00", "30.00"] if direction == "improving" else ["30.00", "20.00", "10.00"])


@pytest.mark.parametrize("expenses", [(9000, 7000, 8000), (9000, 8900, 8800)])  # not monotone / moves under 5 points
async def test_an_unclear_savings_trend_is_not_reported(authed, expenses):
    for month, spent in zip(("2026-08", "2026-09", "2026-10"), expenses):
        await tx(authed, "10000", "salary", f"{month}-01", kind="income")
        await many(authed, "rent", [str(spent - 2000), "1000", "1000"], [2, 3, 4], month)
    assert of_type(await insights(authed), "savings_rate_trend") == []


async def test_cash_flow_needs_income_in_every_one_of_the_three_months(authed):
    for month in ("2026-08", "2026-10"):  # September has no income recorded
        await tx(authed, "10000", "salary", f"{month}-01", kind="income")
    for month in ("2026-08", "2026-09", "2026-10"):
        await many(authed, "rent", ["5000", "5000", "5000"], [2, 3, 4], month)
    body = await insights(authed)
    assert of_type(body, "negative_cashflow") == [] and any("Cash-flow trends need income" in n for n in body["notes"])


# ---------------------------------------------------------------- goals
async def test_goal_findings(authed):
    await tx(authed, "100", "misc", "2026-11-03")
    base = "/api/v1/finance/goals"
    await authed.post(base, json={"name": "Overdue trip", "target_amount": "1000", "currency": "INR", "target_date": "2026-11-01", "saved_amount": "100"})
    behind = (await authed.post(base, json={"name": "Laptop", "target_amount": "60000", "currency": "INR", "target_date": "2027-05-21"})).json()
    await authed.post(f"{base}/{behind['id']}/contributions", json={"amount": "3000", "date": "2026-10-30"})
    await authed.post(base, json={"name": "Nearly there", "target_amount": "1000", "currency": "INR", "saved_amount": "950"})
    ahead = (await authed.post(base, json={"name": "Fine", "target_amount": "60000", "currency": "INR", "target_date": "2027-05-21"})).json()
    await authed.post(f"{base}/{ahead['id']}/contributions", json={"amount": "36000", "date": "2026-10-30"})
    body = await insights(authed)
    assert [i["supporting_data"]["name"] for i in of_type(body, "goal_overdue")] == ["Overdue trip"]
    [slow] = of_type(body, "goal_behind")
    assert slow["supporting_data"]["name"] == "Laptop" and slow["supporting_data"]["recent_monthly_average"] == "1000.00"
    assert slow["severity"] == "notice" and "behind schedule" in slow["title"]
    [close] = of_type(body, "goal_close")
    assert close["supporting_data"]["remaining"] == "50.00" and close["severity"] == "info"
    assert not any(i["supporting_data"].get("name") == "Fine" for i in body["insights"])  # an on-track goal is not nagged about


# ---------------------------------------------------------------- ordering, dismissal, ownership
async def test_insights_are_ordered_by_severity(authed):
    await seed_increase(authed)
    assert [i["severity"] for i in (await insights(authed))["insights"]] == ["warning", "notice"]


async def test_dismissing_hides_an_insight_until_its_data_changes(authed):
    await seed_increase(authed)
    first = await insights(authed)
    category = of_type(first, "category_increase")[0]
    assert (await authed.post(f"{IN}/{category['id']}/dismiss")).status_code == 204
    assert [i["type"] for i in (await insights(authed))["insights"]] == ["spending_change"]
    shown = await insights(authed, include_dismissed="true")
    assert [i["dismissed"] for i in shown["insights"] if i["type"] == "category_increase"] == [True]
    await tx(authed, "500", "dining", "2026-11-19")  # new facts: the dismissed insight deserves a fresh look
    assert "category_increase" in {i["type"] for i in (await insights(authed))["insights"]}


async def test_insights_are_private_and_validated(authed, make_client):
    await seed_increase(authed)
    mine = await insights(authed)
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    theirs = (await other.get(IN)).json()
    assert theirs["insights"] == [] and "not recorded any transactions" in theirs["notes"][0]
    assert (await other.post(f"{IN}/{mine['insights'][0]['id']}/dismiss")).status_code == 404
    assert (await authed.post(f"{IN}/not-an-id/dismiss")).status_code == 422
    assert (await authed.get(f"{IN}?period=last_year")).status_code == 422
    assert (await authed.post(f"{IN}/6b0074c122c043b243c884d5/dismiss")).status_code == 404
    assert len((await insights(authed))["insights"]) == 2  # unaffected by the other user


async def test_insight_endpoints_require_authentication(make_client):
    anon = await make_client()
    assert (await anon.get(IN)).status_code == 401


# ---------------------------------------------------------------- optional explanations are grounded or dropped
def explain_calls(llm) -> int:
    return sum(1 for c in llm.calls if c["kind"] == "complete" and "<facts>" in str(c["messages"][-1].content))


async def test_a_grounded_explanation_is_attached_and_cached(authed, llm):
    await seed_increase(authed)
    llm.insight_explanation = "Spending rose 87% to INR 15,000.00 from INR 8,000.00 over the same days."
    body = await insights(authed, explain="true")
    [change] = of_type(body, "spending_change")
    assert (change["explanation"], change["explanation_source"]) == (llm.insight_explanation, "llm")
    assert of_type(body, "category_increase")[0]["explanation"] is None  # those figures are not in its facts: rejected
    calls_after_first = explain_calls(llm)
    again = await insights(authed, explain="true")
    assert of_type(again, "spending_change")[0]["explanation"] == llm.insight_explanation
    assert explain_calls(llm) == calls_after_first  # the stored explanation is reused; the rejected attempt is not paid for again


@pytest.mark.parametrize("reply", [
    "Spending rose 87% to INR 99,999.00 from INR 8,000.00.",  # an invented figure
    "Your spending went up a lot this month.",  # nothing ties it to the facts
    "Spending rose 87% to INR 15,000.00 from INR 8,000.00. " + "Words. " * 80,  # too long
    "",
])
async def test_ungrounded_explanations_are_discarded(authed, llm, reply):
    await seed_increase(authed)
    llm.insight_explanation = reply
    [change] = of_type(await insights(authed, explain="true"), "spending_change")
    assert change["explanation"] is None and change["explanation_source"] == "deterministic"
    assert change["summary"].startswith("INR 15,000.00 spent")  # the computed summary is always there


async def test_a_failing_model_never_breaks_insights(authed, llm):
    from app.core.errors import LLMProviderError
    await seed_increase(authed)
    llm.fail_complete = LLMProviderError()
    body = await insights(authed, explain="true")
    assert len(body["insights"]) == 2 and all(i["explanation"] is None for i in body["insights"])


async def test_the_model_is_not_called_unless_asked_and_calls_are_capped(authed, llm, monkeypatch):
    await seed_increase(authed)
    llm.insight_explanation = "Spending rose 87% to INR 15,000.00 from INR 8,000.00."
    await insights(authed)
    assert explain_calls(llm) == 0
    monkeypatch.setattr(insights_service, "MAX_EXPLANATIONS", 1)
    await insights(authed, explain="true")
    assert explain_calls(llm) == 1


# ---------------------------------------------------------------- through the agent
async def test_the_agent_reports_insights_with_their_basis(authed, llm):
    await seed_increase(authed)
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "GET_FINANCIAL_INSIGHTS"), action=False)
    text = (await chat(authed, "Any insights about my spending?")).json()["response"]
    assert "[warning] Spending is up 87%" in text and "How: (current spending - previous spending)" in text and "Confidence: medium." in text

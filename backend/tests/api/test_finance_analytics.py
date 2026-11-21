"""Module 3 Phase 4: deterministic analytics. The clock is frozen at Saturday 21 Nov 2026, 10:00 UTC."""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.schemas.intent import Intent
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_finance import run
from tests.conftest import register
from tests.fakes.fake_tools import step

TX = "/api/v1/finance/transactions"
A = "/api/v1/finance/analytics"
NOW = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    import app.utils.periods as periods
    monkeypatch.setattr(periods, "utcnow", lambda: NOW)


async def tx(authed, amount, category, on, *, kind="expense", currency="INR", **extra):
    r = await authed.post(f"{TX}?kind={kind}", json={"amount": amount, "currency": currency, "category": category, "date": on,
                                                      "allow_duplicate": True, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def get(authed, path, **params):
    r = await authed.get(f"{A}/{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def money(value) -> Decimal:
    return Decimal(value)


# ---------------------------------------------------------------- the worked example: "How much did I spend on food this month?"
async def test_spend_on_food_this_month_is_computed_by_the_backend_over_a_stated_period(authed, llm):
    await tx(authed, "1200", "groceries", "2026-11-03")
    await tx(authed, "450.50", "dining", "2026-11-10")
    await tx(authed, "500", "fuel", "2026-11-12")  # not food
    await tx(authed, "1000", "groceries", "2026-10-05")
    await tx(authed, "300", "dining", "2026-10-28")  # outside the same-days comparison window
    body = await run(authed, llm, "How much did I spend on food this month?",
                     step("s1", "FINANCE", "GET_SPENDING_SUMMARY", category="food", period="month"), action=False)
    text = body["response"]
    assert "November 2026 (groceries, dining)" in text and "spent INR 1,650.50" in text and "2 transaction(s)" in text
    assert "spending +65% vs the same days of the previous period" in text  # 1650.50 vs 1000.00 (Oct 1-21), not the full October
    assert "still in progress (21 of 30 days)" in text
    # the same answer over REST, with the period and what 'food' covered stated explicitly
    summary = await get(authed, "summary", category="food")
    assert summary["period"]["label"] == "November 2026" and summary["included_categories"] == ["groceries", "dining"]
    inr = summary["currencies"][0]
    assert (inr["expense"], inr["comparison"]["basis"], inr["comparison"]["expense"]) == ("1650.50", "same_elapsed_days", "1000.00")


async def test_no_llm_call_is_made_to_compute_an_amount(authed, llm):
    await tx(authed, "100", "groceries", "2026-11-03")
    await run(authed, llm, "food?", step("s1", "FINANCE", "GET_SPENDING_SUMMARY", category="food"), action=False)
    assert [c["kind"] for c in llm.calls if c["kind"] not in ("structured", "plan", "stream", "complete")] == []  # only intent + plan


async def test_a_users_own_category_beats_a_group_word(authed):
    await authed.post("/api/v1/finance/categories", json={"name": "Food"})  # now 'food' is theirs, not groceries+dining
    await tx(authed, "100", "food", "2026-11-03")
    await tx(authed, "900", "groceries", "2026-11-04")
    summary = await get(authed, "summary", category="food")
    assert summary["included_categories"] == ["food"] and summary["currencies"][0]["expense"] == "100.00"


async def test_subcategory_and_free_text_category_filters(authed):
    await authed.post(TX, json={"amount": "120", "currency": "INR", "description": "Swiggy order", "date": "2026-11-05"})
    await tx(authed, "300", "dining", "2026-11-06")
    await tx(authed, "50", "pet toys", "2026-11-07")
    assert (await get(authed, "summary", category="food delivery"))["currencies"][0]["expense"] == "120.00"
    assert (await get(authed, "summary", category="dining"))["currencies"][0]["expense"] == "420.00"
    assert (await get(authed, "summary", category="Pet Toys"))["currencies"][0]["expense"] == "50.00"


# ---------------------------------------------------------------- exact arithmetic
async def test_summary_figures_are_exact_decimals(authed):
    await tx(authed, "50000", "salary", "2026-11-01", kind="income")
    await tx(authed, "10000", "rent", "2026-11-02")
    await tx(authed, "2345.67", "groceries", "2026-11-05")
    c = (await get(authed, "summary"))["currencies"][0]
    expense = Decimal("12345.67")
    assert (c["income"], c["expense"], c["net"]) == ("50000.00", "12345.67", "37654.33")
    assert c["savings_rate_percent"] == "75.31"  # 37654.33 / 50000 = 75.30866 %
    assert c["average_daily_expense"] == str((expense / 21).quantize(Decimal("0.01"), ROUND_HALF_UP)) == "587.89"  # 21 days elapsed
    assert [(t["category"], t["amount"], t["percent"]) for t in c["top_categories"]] == [("rent", "10000.00", 81), ("groceries", "2345.67", 18)]


async def test_ten_payments_of_ten_paise_sum_to_exactly_one_rupee(authed):
    for day in range(1, 11):
        await tx(authed, "0.10", "misc", f"2026-11-{day:02d}")  # a float sum would be 0.9999999999999999
    assert (await get(authed, "summary"))["currencies"][0]["expense"] == "1.00"


async def test_savings_rate_needs_income_and_says_so(authed):
    await tx(authed, "100", "groceries", "2026-11-03")
    body = await get(authed, "summary")
    assert body["currencies"][0]["savings_rate_percent"] is None
    assert any("savings rate needs recorded income" in n for n in body["notes"])


async def test_average_daily_spend_uses_elapsed_days_for_the_current_month_and_all_days_for_a_past_one(authed):
    await tx(authed, "2100", "groceries", "2026-11-03")
    await tx(authed, "3100", "groceries", "2026-10-03")
    assert (await get(authed, "summary"))["currencies"][0]["average_daily_expense"] == "100.00"  # 2100 / 21 days so far
    last = await get(authed, "summary", period="last_month")
    assert last["currencies"][0]["average_daily_expense"] == "100.00" and not last["period"]["in_progress"]  # 3100 / 31 days


# ---------------------------------------------------------------- "no data" is not "zero"
async def test_a_user_with_no_records_is_told_there_is_nothing_to_analyse(authed, llm):
    body = await get(authed, "summary")
    assert body["currencies"] == [] and body["coverage"]["has_data"] is False and body["coverage"]["earliest_record"] is None
    assert "You have not recorded any transactions yet" in body["notes"][0]
    text = (await run(authed, llm, "How much did I spend?", step("s1", "FINANCE", "GET_SPENDING_SUMMARY"), action=False))["response"]
    assert "Nothing to report" in text and "not recorded any transactions" in text and "INR 0" not in text


async def test_an_empty_period_is_reported_as_no_data_not_as_zero_spending(authed, llm):
    await tx(authed, "100", "groceries", "2026-09-10")
    body = await get(authed, "summary")
    assert body["currencies"] == [] and body["coverage"]["has_data"] is False and body["coverage"]["earliest_record"] == "2026-09-10"
    assert any("not the same as spending nothing" in n for n in body["notes"])


async def test_a_period_before_the_first_record_may_be_incomplete(authed):
    await tx(authed, "100", "groceries", "2026-11-05")
    body = await get(authed, "summary")
    assert body["coverage"]["starts_before_first_record"] is True
    assert any("earliest recorded transaction is 2026-11-05" in n and "may be incomplete" in n for n in body["notes"])
    assert (await get(authed, "summary", period="today"))["coverage"]["starts_before_first_record"] is False


async def test_pending_and_deleted_transactions_are_never_counted(authed):
    await tx(authed, "100", "groceries", "2026-11-03")
    await tx(authed, "900", "groceries", "2026-11-04", status="pending")
    gone = await tx(authed, "700", "groceries", "2026-11-05")
    await authed.delete(f"{TX}/{gone['id']}")
    body = await get(authed, "summary")
    assert body["currencies"][0]["expense"] == "100.00" and body["coverage"]["pending_excluded"] == 1
    assert any("1 pending transaction(s) are not counted" in n for n in body["notes"])


async def test_currencies_are_reported_separately_and_never_combined(authed):
    await tx(authed, "100", "travel", "2026-11-03", currency="INR")
    await tx(authed, "100", "travel", "2026-11-04", currency="USD")
    body = await get(authed, "summary")
    assert {c["currency"]: c["expense"] for c in body["currencies"]} == {"INR": "100.00", "USD": "100.00"}
    assert any("never converted or added together" in n for n in body["notes"])
    assert [c["currency"] for c in (await get(authed, "summary", currency="usd"))["currencies"]] == ["USD"]


async def test_a_scan_that_hits_the_limit_is_flagged_as_a_lower_bound(authed, monkeypatch):
    import app.repositories.finance_repository as repo
    for n in range(5):
        await tx(authed, f"{10 + n}", "misc", f"2026-11-{n + 1:02d}")
    monkeypatch.setattr(repo, "MAX_SCAN", 3)
    body = await get(authed, "summary")
    assert body["coverage"]["truncated"] is True and any("lower bounds" in n for n in body["notes"])


# ---------------------------------------------------------------- periods
async def test_named_periods_and_custom_ranges_are_inclusive(authed):
    await tx(authed, "1", "misc", "2026-11-09")
    await tx(authed, "2", "misc", "2026-11-15")
    await tx(authed, "4", "misc", "2026-11-16")
    await tx(authed, "8", "misc", "2026-11-21")
    def total(body): return body["currencies"][0]["expense"]
    assert total(await get(authed, "summary", period="today")) == "8.00"
    assert total(await get(authed, "summary", period="week")) == "12.00"  # Nov 16-22
    assert total(await get(authed, "summary", period="last_week")) == "3.00"  # Nov 9-15, both ends included
    assert total(await get(authed, "summary", from_date="2026-11-15", to_date="2026-11-16")) == "6.00"


async def test_the_users_timezone_decides_which_day_today_is(authed, monkeypatch):
    import app.utils.periods as periods
    monkeypatch.setattr(periods, "utcnow", lambda: datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc))  # Dec 1, 00:30 in Kolkata
    await tx(authed, "5", "misc", "2026-11-30")
    assert (await get(authed, "summary", period="today"))["period"]["start"] == "2026-11-30"
    await authed.patch("/api/v1/users/me", json={"preferences": {"timezone": "Asia/Kolkata"}})
    assert (await get(authed, "summary", period="today"))["period"]["start"] == "2026-12-01"
    assert (await get(authed, "summary", period="month"))["period"]["start"] == "2026-12-01"


@pytest.mark.parametrize("query", ["period=custom", "from_date=2026-11-01", "from_date=2026-11-10&to_date=2026-11-01",
                                   "period=fortnight", "currency=1%243", "from_date=2010-01-01&to_date=2026-11-01"])
async def test_invalid_period_queries_are_422(authed, query):
    assert (await authed.get(f"{A}/summary?{query}")).status_code == 422


# ---------------------------------------------------------------- trends
async def test_trends_show_every_month_including_empty_ones(authed, llm):
    await tx(authed, "100", "groceries", "2026-08-10")
    await tx(authed, "300", "groceries", "2026-10-10")
    await tx(authed, "150", "groceries", "2026-11-10")
    await tx(authed, "1000", "salary", "2026-11-01", kind="income")
    body = await get(authed, "trends", months=4)
    points = body["currencies"][0]["points"]
    assert [p["month"] for p in points] == ["2026-08", "2026-09", "2026-10", "2026-11"]
    assert [p["expense"] for p in points] == ["100.00", "0.00", "300.00", "150.00"]
    assert [p["transactions"] for p in points] == [1, 0, 1, 2]  # September: nothing recorded (not "spent 0" by evidence)
    assert [p["expense_change_percent"] for p in points] == [None, None, None, -50]  # no change is claimed for a month with no records
    assert [p["in_progress"] for p in points] == [False, False, False, True] and body["currencies"][0]["highest_expense_month"] == "2026-10"
    text = (await run(authed, llm, "Show my spending trend", step("s1", "FINANCE", "GET_SPENDING_TRENDS", months="4"), action=False))["response"]
    assert "2026-09: spent INR 0.00, income INR 0.00 (nothing recorded)" in text and "-100%" not in text and "Highest spending month: 2026-10" in text
    assert "current month is still in progress" in text


@pytest.mark.parametrize("months", [0, 1, 25])
async def test_trend_month_bounds(authed, months):
    assert (await authed.get(f"{A}/trends?months={months}")).status_code == 422


async def test_trends_with_no_data_say_so(authed):
    body = await get(authed, "trends")
    assert body["currencies"] == [] and body["coverage"]["has_data"] is False


# ---------------------------------------------------------------- category breakdown
async def test_category_breakdown_with_subcategories_and_income(authed, llm):
    await tx(authed, "600", "groceries", "2026-11-02")
    await tx(authed, "100", "fuel", "2026-11-03")
    await authed.post(TX, json={"amount": "200", "currency": "INR", "description": "Swiggy order", "date": "2026-11-04"})
    await tx(authed, "100", "dining", "2026-11-05")
    await tx(authed, "5000", "salary", "2026-11-01", kind="income")
    expense = (await get(authed, "categories"))["currencies"][0]
    assert expense["total"] == "1000.00"
    assert [(r["category"], r["amount"], r["percent"]) for r in expense["rows"]] == [("groceries", "600.00", 60), ("dining", "300.00", 30), ("fuel", "100.00", 10)]
    assert expense["rows"][1]["subcategories"] == [{"subcategory": "food_delivery", "amount": "200.00", "percent": 20}]
    income = (await get(authed, "categories", type="income"))["currencies"][0]
    assert income["rows"][0]["category"] == "salary" and income["total"] == "5000.00"
    text = (await run(authed, llm, "Where does my money go?", step("s1", "FINANCE", "GET_CATEGORY_BREAKDOWN"), action=False))["response"]
    assert "groceries: INR 600.00 (60%, 1 transaction(s))" in text


# ---------------------------------------------------------------- recurring payments
async def seed_recurring(authed):
    for d in ("2026-06-05", "2026-07-05", "2026-08-05", "2026-09-05", "2026-10-05", "2026-11-05"):
        await tx(authed, "649", "entertainment", d, description="Netflix 4521")
    for d in ("2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01"):
        await tx(authed, "25000", "rent", d, description="House rent")
    for d, amount in (("2026-08-12", "1800"), ("2026-09-12", "1950"), ("2026-10-12", "2100"), ("2026-11-12", "1900")):
        await tx(authed, amount, "utilities", d, description="Electricity bill 77")
    for d in ("2026-10-03", "2026-10-10", "2026-10-17", "2026-10-24", "2026-10-31", "2026-11-07", "2026-11-14"):
        await tx(authed, "500", "healthcare", d, description="Gym session")
    for d in ("2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01"):
        await tx(authed, "200", "entertainment", d, description="Old magazine")  # stopped months ago
    for d in ("2026-01-05", "2026-01-08", "2026-02-17", "2026-03-31", "2026-06-29"):
        await tx(authed, "90", "dining", d, description="Corner coffee")  # irregular gaps: not a pattern
    for d in ("2026-05-10", "2026-06-10", "2026-07-10", "2026-08-10"):
        await tx(authed, "100" if d[6] in "57" else "300", "shopping", d, description="Impulse buys")  # amounts swing wildly
    for d in ("2026-04-02", "2026-10-02"):
        await tx(authed, "5000", "insurance", d, description="Insurance premium")  # only two payments


async def test_recurring_payments_are_detected_with_evidence_and_nothing_is_invented(authed, llm):
    await seed_recurring(authed)
    body = await get(authed, "recurring")
    by_name = {i["description"]: i for i in body["items"]}
    assert set(by_name) == {"Netflix 4521", "House rent", "Electricity bill 77", "Gym session", "Old magazine"}  # no coffee, impulse, insurance
    netflix, gym, electricity, old = by_name["Netflix 4521"], by_name["Gym session"], by_name["Electricity bill 77"], by_name["Old magazine"]
    assert (netflix["frequency"], netflix["occurrences"], netflix["confidence"], netflix["amount_stable"]) == ("monthly", 6, "high", True)
    assert netflix["next_expected"] == "2026-12-06" and netflix["last_date"] == "2026-11-05"  # last payment + the median gap (31 days)
    assert "6 payments, about every 31 days" in netflix["evidence"]
    assert (gym["frequency"], gym["monthly_equivalent"]) == ("weekly", "2166.67")  # 500 x 52 / 12
    assert (electricity["amount_stable"], electricity["typical_amount"], electricity["confidence"]) == (False, "1925.00", "medium")
    assert old["active"] is False and old["last_date"] == "2026-06-01"
    assert [i["description"] for i in body["items"]][:2] == ["House rent", "Gym session"]  # biggest monthly cost first
    assert body["totals"] == [{"currency": "INR", "monthly_total": "29740.67", "active_items": 4}]  # the stopped one is excluded
    text = (await run(authed, llm, "What subscriptions do I have?", step("s1", "FINANCE", "DETECT_RECURRING"), action=False))["response"]
    assert "Active recurring total: about INR 29,740.67 a month across 4 item(s)" in text and "looks stopped" in text


async def test_recurring_income_and_thresholds(authed):
    for d in ("2026-08-30", "2026-09-30", "2026-10-30"):
        await tx(authed, "75000", "salary", d, kind="income", description="Acme payroll")
    assert (await get(authed, "recurring", type="income"))["items"][0]["description"] == "Acme payroll"
    assert (await get(authed, "recurring", type="income", min_occurrences=4))["items"] == []  # needs more evidence
    assert (await get(authed, "recurring"))["items"] == []  # those are income, not expenses


async def test_recurring_with_no_data_says_so_and_validates_input(authed):
    body = await get(authed, "recurring")
    assert body["items"] == [] and any("not the same as having no recurring payments" in n for n in body["notes"])
    for query in ("lookback_months=2", "min_occurrences=2", "type=both"):
        assert (await authed.get(f"{A}/recurring?{query}")).status_code == 422


async def test_recurring_ignores_transactions_without_descriptions(authed):
    for d in ("2026-08-05", "2026-09-05", "2026-10-05"):
        await tx(authed, "100", "groceries", d)  # same amount, same day each month, but nothing identifies the payee
    assert (await get(authed, "recurring"))["items"] == []


# ---------------------------------------------------------------- ownership
async def test_analytics_only_see_the_callers_data(authed, make_client):
    await tx(authed, "999", "groceries", "2026-11-03")
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    for path in ("summary", "trends", "categories", "recurring"):
        body = (await other.get(f"{A}/{path}")).json()
        assert body["coverage"]["has_data"] is False and body["coverage"]["earliest_record"] is None
    assert (await get(authed, "summary"))["currencies"][0]["expense"] == "999.00"


@pytest.mark.parametrize("path", ["summary", "trends", "categories", "recurring"])
async def test_analytics_require_authentication(client, path):
    assert (await client.get(f"{A}/{path}")).status_code == 401

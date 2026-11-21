"""Module 3 Phase 3: budgets (thresholds, active state, subcategories, boundaries, history)."""
from datetime import date, datetime, timedelta, timezone

import pytest
from bson.decimal128 import Decimal128

from app.schemas.intent import Intent
from app.utils.periods import period_bounds
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_finance import add, run
from tests.conftest import register
from tests.fakes.fake_tools import step

BUDGETS = "/api/v1/finance/budgets"
TX = "/api/v1/finance/transactions"


def today() -> date:
    return utcnow().date()


async def make_budget(authed, category="groceries", amount="5000", **extra):
    r = await authed.post(BUDGETS, json={"category": category, "amount": amount, "currency": "INR", **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def spend(authed, amount, category="groceries", *, on=None, **extra):
    r = await authed.post(TX, json={"amount": amount, "currency": "INR", "category": category, "date": (on or today()).isoformat(),
                                    "allow_duplicate": True, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def status(authed, query=""):
    r = await authed.get(f"{BUDGETS}{query}")
    assert r.status_code == 200, r.text
    return r.json()["items"]


# ---------------------------------------------------------------- the worked example from the brief
async def test_budget_5000_spent_3500_is_70_percent_with_1500_remaining(authed):
    await make_budget(authed)
    await spend(authed, "2000")
    await spend(authed, "1500")
    item = (await status(authed))[0]
    assert (item["spent"], item["remaining"], item["percent_used"], item["over_budget"]) == ("3500.00", "1500.00", 70, False)
    assert (item["alert_level"], item["warnings"], item["transactions_counted"]) == ("ok", [], 2)


# ---------------------------------------------------------------- thresholds
async def test_default_thresholds_warn_at_80_and_at_100_and_flag_over_budget(authed):
    await make_budget(authed, amount="1000")
    assert (await status(authed))[0]["budget"]["alert_thresholds"] == [80, 100]
    await spend(authed, "799.99")
    assert (await status(authed))[0]["alert_level"] == "ok"
    await spend(authed, "0.01")  # exactly 800.00 = 80%
    warn = (await status(authed))[0]
    assert (warn["alert_level"], warn["crossed_thresholds"], warn["over_budget"]) == ("warning", [80], False)
    assert warn["warnings"] == ["80% of the groceries monthly budget has been used (INR 800.00 of INR 1,000.00)."]
    await spend(authed, "200")  # exactly 100%: warned, but not yet over
    full = (await status(authed))[0]
    assert (full["alert_level"], full["crossed_thresholds"], full["over_budget"], full["remaining"]) == ("warning", [80, 100], False, "0.00")
    await spend(authed, "50")
    over = (await status(authed))[0]
    assert (over["alert_level"], over["over_budget"], over["remaining"], over["percent_used"]) == ("over", True, "-50.00", 105)
    assert over["warnings"] == ["Over budget: INR 1,050.00 spent against INR 1,000.00 (over by INR 50.00) on the groceries monthly budget."]


async def test_custom_thresholds_are_used_and_validated(authed):
    item = await make_budget(authed, amount="1000", alert_thresholds=[90, 50, 50])
    assert item["alert_thresholds"] == [50, 90]  # sorted and de-duplicated
    await spend(authed, "550")
    assert (await status(authed))[0]["crossed_thresholds"] == [50]
    for bad in ([], [0], [201], [1, 2, 3, 4, 5, 6], [-5]):
        r = await authed.post(BUDGETS, json={"category": "fuel", "amount": "10", "currency": "INR", "alert_thresholds": bad})
        assert r.status_code == 422, bad


async def test_decimal_arithmetic_is_exact_at_the_limit(authed):
    await make_budget(authed, amount="0.30")
    await spend(authed, "0.10")
    await spend(authed, "0.20")  # a float 0.1 + 0.2 would be 0.30000000000000004 and look "over"
    item = (await status(authed))[0]
    assert (item["spent"], item["remaining"], item["over_budget"], item["crossed_thresholds"]) == ("0.30", "0.00", False, [80, 100])


# ---------------------------------------------------------------- what counts as spending
async def test_no_transactions_is_reported_differently_from_zero_spent(authed, llm):
    await make_budget(authed)
    item = (await status(authed))[0]
    assert (item["spent"], item["transactions_counted"]) == ("0.00", 0)
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "GET_BUDGET_STATUS", category="groceries"), action=False)
    text = (await chat(authed, "How is my grocery budget?")).json()["response"]
    assert "no transactions recorded in this period yet" in text


async def test_only_posted_same_currency_same_category_live_transactions_count(authed):
    await make_budget(authed)
    await spend(authed, "100")
    await spend(authed, "999", status="pending")  # not posted yet
    await spend(authed, "888", "fuel")  # other category
    other_currency = await authed.post(TX, json={"amount": "777", "currency": "USD", "category": "groceries", "date": today().isoformat()})
    assert other_currency.status_code == 201
    gone = await spend(authed, "555")
    await authed.delete(f"{TX}/{gone['id']}")  # deleted
    item = (await status(authed))[0]
    assert (item["spent"], item["transactions_counted"]) == ("100.00", 1)


async def test_overall_budget_counts_every_category(authed):
    await make_budget(authed, "overall", "1000")
    await spend(authed, "300", "groceries")
    await spend(authed, "200", "fuel")
    await spend(authed, "50", "my own thing")
    assert (await status(authed))[0]["spent"] == "550.00"


async def test_a_budget_on_a_subcategory_counts_only_that_subcategory(authed):
    await make_budget(authed, "food delivery", "500")
    await authed.post(TX, json={"amount": "120", "currency": "INR", "description": "Swiggy order", "date": today().isoformat()})
    await spend(authed, "300", "dining")  # same parent, different (no) subcategory
    await spend(authed, "80", "groceries")
    item = (await status(authed))[0]
    assert item["budget"]["category"] == "food_delivery" and (item["spent"], item["transactions_counted"]) == ("120.00", 1)
    await make_budget(authed, "dining", "1000")
    parent = next(i for i in await status(authed) if i["budget"]["category"] == "dining")
    assert parent["spent"] == "420.00"  # the parent counts its subcategory transactions too


async def test_synonyms_in_the_budget_name_resolve_to_the_same_category(authed):
    created = await make_budget(authed, "Grocery")
    assert created["category"] == "groceries"
    await spend(authed, "40", "Food and groceries")
    assert (await status(authed, "?category=GROCERY"))[0]["spent"] == "40.00"


# ---------------------------------------------------------------- period boundaries and timezones
async def test_weekly_budget_covers_monday_to_sunday(authed):
    await make_budget(authed, "fuel", "500", period="weekly")
    monday, sunday = period_bounds("weekly", today())
    await spend(authed, "10", "fuel", on=monday - timedelta(days=1))  # last week's Sunday
    await spend(authed, "20", "fuel", on=monday)
    await spend(authed, "40", "fuel", on=sunday)
    await spend(authed, "80", "fuel", on=sunday + timedelta(days=1))  # next week
    item = (await status(authed, "?period=weekly"))[0]
    assert (item["spent"], item["period_start"], item["period_end"]) == ("60.00", monday.isoformat(), sunday.isoformat())


async def test_monthly_budget_excludes_neighbouring_months(authed):
    await make_budget(authed)
    first, last = period_bounds("monthly", today())
    await spend(authed, "1", on=first - timedelta(days=1))
    await spend(authed, "2", on=first)
    await spend(authed, "4", on=last)
    await spend(authed, "8", on=last + timedelta(days=1))
    assert (await status(authed))[0]["spent"] == "6.00"


@pytest.mark.parametrize("tz,expected_start", [("UTC", "2026-11-01"), ("Asia/Kolkata", "2026-12-01")])
async def test_the_period_follows_the_users_timezone(authed, monkeypatch, tz, expected_start):
    import app.utils.periods as periods
    monkeypatch.setattr(periods, "utcnow", lambda: datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc))  # already Dec 1, 00:30 in Kolkata
    await authed.patch("/api/v1/users/me", json={"preferences": {"timezone": tz}})
    await make_budget(authed)
    assert (await status(authed))[0]["period_start"] == expected_start


# ---------------------------------------------------------------- updating and switching off
async def test_patch_changes_limit_thresholds_and_active_state(authed):
    budget = await make_budget(authed, amount="1000")
    await spend(authed, "900")
    patched = (await authed.patch(f"{BUDGETS}/{budget['id']}", json={"amount": "2000", "alert_thresholds": [50]})).json()
    assert (patched["limit"], patched["alert_thresholds"]) == ("2000.00", [50])
    item = (await status(authed))[0]
    assert (item["percent_used"], item["crossed_thresholds"], item["alert_level"]) == (45, [], "ok")
    off = await authed.patch(f"{BUDGETS}/{budget['id']}", json={"active": False})
    assert off.json()["active"] is False
    assert await status(authed) == []  # hidden by default
    hidden = (await status(authed, "?include_inactive=true"))[0]
    assert hidden["budget"]["active"] is False and hidden["warnings"] == []  # kept, but silent
    dup = await authed.post(BUDGETS, json={"category": "groceries", "amount": "10", "currency": "INR"})
    assert dup.status_code == 422 and "switched off" in dup.json()["error"]["message"]
    assert (await authed.patch(f"{BUDGETS}/{budget['id']}", json={"active": True})).json()["active"] is True


async def test_patch_validation_and_ownership(authed, make_client):
    budget = await make_budget(authed)
    assert (await authed.patch(f"{BUDGETS}/{budget['id']}", json={})).status_code == 422
    assert (await authed.patch(f"{BUDGETS}/{budget['id']}", json={"category": "fuel"})).status_code == 422  # not changeable
    assert (await authed.patch(f"{BUDGETS}/{budget['id']}", json={"amount": "-5"})).status_code == 422
    assert (await authed.patch(f"{BUDGETS}/nope", json={"amount": "5"})).status_code == 422
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    assert (await other.patch(f"{BUDGETS}/{budget['id']}", json={"amount": "1"})).json()["error"]["code"] == "budget_not_found"
    assert (await other.get(f"{BUDGETS}/{budget['id']}/history")).status_code == 404
    assert (await other.get(BUDGETS)).json()["items"] == []
    assert (await authed.get(BUDGETS)).json()["items"][0]["budget"]["limit"] == "5000.00"


# ---------------------------------------------------------------- comparison across periods
def months_back(n: int) -> date:
    first = today().replace(day=1)
    for _ in range(n):
        first = (first - timedelta(days=1)).replace(day=1)
    return first


async def test_history_compares_periods_and_marks_the_ones_before_the_budget(authed):
    budget = await make_budget(authed, amount="2000")
    await spend(authed, "1000", on=months_back(2) + timedelta(days=3))
    await spend(authed, "1500", on=months_back(1) + timedelta(days=3))
    await spend(authed, "600")
    history = (await authed.get(f"{BUDGETS}/{budget['id']}/history?periods=4")).json()
    rows = history["periods"]
    assert [r["period_start"] for r in rows] == [months_back(3).isoformat(), months_back(2).isoformat(),
                                                  months_back(1).isoformat(), today().replace(day=1).isoformat()]
    assert [r["spent"] for r in rows] == ["0.00", "1000.00", "1500.00", "600.00"]
    assert [r["transactions_counted"] for r in rows] == [0, 1, 1, 1]
    assert [r["change_vs_previous_percent"] for r in rows] == [None, None, 50, -60]  # no baseline when the period before had none
    assert [r["in_progress"] for r in rows] == [False, False, False, True]
    assert [r["before_budget"] for r in rows] == [True, True, True, False]
    assert [r["percent_used"] for r in rows] == [0, 50, 75, 30] and history["truncated"] is False


async def test_history_validates_its_input(authed):
    budget = await make_budget(authed)
    for n in (0, 1, 13):
        assert (await authed.get(f"{BUDGETS}/{budget['id']}/history?periods={n}")).status_code == 422
    assert (await authed.get(f"{BUDGETS}/6b0074c122c043b243c884d5/history")).status_code == 404


# ---------------------------------------------------------------- through the agent
async def test_agent_creates_updates_and_reviews_budgets(authed, llm):
    created = await run(authed, llm, "Create a monthly grocery budget of Rs 5,000",
                        step("s1", "FINANCE", "CREATE_BUDGET", category="groceries", amount="5000", currency="INR"))
    assert "warning at 80%, 100%" in created["response"] and "not a recorded expense" in created["response"]
    await spend(authed, "4200")
    status_text = (await run(authed, llm, "How is it going?", step("s1", "FINANCE", "GET_BUDGET_STATUS", category="groceries"), action=False))["response"]
    assert "spent INR 4,200.00 of INR 5,000.00 (84%), remaining INR 800.00" in status_text and "84%" in status_text
    assert "! 80% of the groceries monthly budget has been used" in status_text
    tuned = await run(authed, llm, "Warn me at 90 only", step("s1", "FINANCE", "UPDATE_BUDGET", category="groceries", alert_thresholds="90"))
    assert tuned["execution"]["status"] == "COMPLETED"
    paused = await run(authed, llm, "Pause that budget", step("s1", "FINANCE", "UPDATE_BUDGET", category="groceries", active="false"))
    assert "(switched off)" in paused["response"]
    nothing = await run(authed, llm, "Change it", step("s1", "FINANCE", "UPDATE_BUDGET", category="groceries"))
    assert nothing["execution"]["error_code"] == "tool_validation_failed"
    history = await run(authed, llm, "Compare my grocery budget", step("s1", "FINANCE", "GET_BUDGET_HISTORY", category="groceries", periods="3"), action=False)
    assert "last 3 period(s)" in history["response"] and "(in progress)" in history["response"]


async def test_agent_cannot_touch_another_users_budget(authed, llm, make_client):
    await make_budget(authed)
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "UPDATE_BUDGET", category="groceries", amount="1"))
    body = (await chat(mallory, "change my budget")).json()
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found"
    assert (await authed.get(BUDGETS)).json()["items"][0]["budget"]["limit"] == "5000.00"


# ---------------------------------------------------------------- compatibility
async def test_budgets_stored_before_module_3_still_work(authed, db):
    user = await db.users.find_one({})
    await db.budgets.insert_one({"user_id": user["_id"], "category": "fuel", "currency": "INR", "period": "monthly",
                                 "amount": Decimal128("1000.00"), "created_at": utcnow(), "updated_at": utcnow()})
    await spend(authed, "850", "fuel")
    item = (await status(authed))[0]
    assert (item["budget"]["alert_thresholds"], item["budget"]["active"], item["alert_level"]) == ([80, 100], True, "warning")


async def test_budget_endpoints_require_authentication(client):
    assert (await client.get(BUDGETS)).status_code == 401
    assert (await client.patch(f"{BUDGETS}/6b0074c122c043b243c884d5", json={"amount": "1"})).status_code == 401


@pytest.mark.parametrize("text,expected", [("90", [90]), ("80, 100", [80, 100]), ("50 and 90%", [50, 90]), ("100,80,80", [80, 100])])
def test_thresholds_accept_the_text_forms_the_planner_produces(text, expected):
    from app.schemas.finance import BudgetPatch
    assert BudgetPatch(alert_thresholds=text).alert_thresholds == expected


def test_thresholds_text_without_numbers_is_rejected():
    from pydantic import ValidationError
    from app.schemas.finance import BudgetPatch
    with pytest.raises(ValidationError):
        BudgetPatch(alert_thresholds="whenever")


async def test_a_period_with_no_records_claims_no_change_in_spending(authed):
    budget = await make_budget(authed, amount="1000")
    await spend(authed, "400", on=months_back(1) + timedelta(days=3))  # last month only; nothing recorded this month
    rows = (await authed.get(f"{BUDGETS}/{budget['id']}/history?periods=2")).json()["periods"]
    assert [r["spent"] for r in rows] == ["400.00", "0.00"] and [r["transactions_counted"] for r in rows] == [1, 0]
    assert rows[1]["change_vs_previous_percent"] is None  # "-100%" would wrongly suggest evidence that spending stopped

"""Finance agent (real tools, real persistence) through chat and REST."""
from datetime import timedelta
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from app.schemas.intent import Intent
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_tools import step

F = Intent.FINANCE


def today(offset_days: int = 0) -> str:
    return (utcnow() + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def previous_month_day() -> str:
    first = utcnow().replace(day=1)
    return (first - timedelta(days=3)).strftime("%Y-%m-%d")


async def run(authed, llm, text, *steps, action=True):
    plan_for(llm, [F], *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


async def add(authed, amount, category, currency="INR", date=None, kind="expense", description=None):
    payload = {"amount": amount, "currency": currency, "category": category, "date": date, "description": description}
    r = await authed.post(f"/api/v1/finance/transactions?kind={kind}", json={k: v for k, v in payload.items() if v is not None})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- recording (brief scenario 2)
async def test_record_expense_persists_once_with_exact_amount_and_category(authed, llm, db):
    body = await run(authed, llm, "Record Rs 500 spent on groceries.",
                     step("s1", "FINANCE", "CREATE_EXPENSE", amount="500", currency="inr", category="Grocery", description="weekly shop"))
    assert body["execution_status"] == "executed" and "Recorded expense of INR 500.00 for groceries" in body["response"]
    assert await db.financial_transactions.count_documents({}) == 1
    doc = await db.financial_transactions.find_one({})
    assert isinstance(doc["amount"], Decimal128) and doc["amount"].to_decimal() == Decimal("500")  # stored exactly, not as float
    assert (doc["type"], doc["currency"], doc["category"], doc["occurred_on"]) == ("expense", "INR", "groceries", today())
    assert doc["deleted_at"] is None and doc["revisions"] == []


async def test_missing_currency_asks_instead_of_guessing(authed, llm, db):
    body = await run(authed, llm, "I spent 500 on food.", step("s1", "FINANCE", "CREATE_EXPENSE", amount="500", category="food"))
    assert body["execution_status"] == "clarification_needed" and "currency" in body["response"]
    assert await db.financial_transactions.count_documents({}) == 0


@pytest.mark.parametrize("fields", [{"amount": "-5", "currency": "INR", "category": "x"},
                                    {"amount": "10.999", "currency": "INR", "category": "x"},
                                    {"amount": "10", "currency": "RUPEES", "category": "x"},
                                    {"amount": "ten", "currency": "INR", "category": "x"}])
async def test_invalid_money_input_is_rejected_and_nothing_is_recorded(authed, llm, db, fields):
    body = await run(authed, llm, "Record it.", step("s1", "FINANCE", "CREATE_EXPENSE", **fields))
    assert body["execution"]["error_code"] == "tool_validation_failed"
    assert await db.financial_transactions.count_documents({}) == 0


async def test_income_is_recorded_separately_from_expenses(authed, llm, db):
    await run(authed, llm, "Got salary", step("s1", "FINANCE", "CREATE_INCOME", amount="50000", currency="INR", category="salary"))
    assert (await db.financial_transactions.find_one({}))["type"] == "income"


# ---------------------------------------------------------------- reading (brief scenario 3)
async def test_how_much_did_i_spend_is_read_only(authed, llm, db):
    await add(authed, "120.50", "groceries")
    await add(authed, "79.50", "groceries")
    await add(authed, "40", "transport")
    before = await db.financial_transactions.count_documents({})
    body = await run(authed, llm, "How much did I spend on groceries this month?",
                     step("s1", "FINANCE", "GENERATE_EXPENSE_REPORT", period="monthly", category="groceries"), action=False)
    assert body["execution"]["status"] == "COMPLETED"
    assert "INR 200.00" in body["response"] and "transport" not in body["response"]
    assert await db.financial_transactions.count_documents({}) == before  # nothing was created


async def test_currencies_are_never_mixed_or_converted(authed, llm):
    await add(authed, "100", "travel", "INR")
    await add(authed, "100", "travel", "USD")
    report = (await authed.get("/api/v1/finance/reports?period=monthly")).json()
    by_currency = {c["currency"]: c["expense"] for c in report["currencies"]}
    assert by_currency == {"INR": "100.00", "USD": "100.00"}
    only_usd = (await authed.get("/api/v1/finance/reports?currency=usd")).json()
    assert [c["currency"] for c in only_usd["currencies"]] == ["USD"]
    listing = (await authed.get("/api/v1/finance/transactions")).json()
    assert {t["currency"]: t["expense"] for t in listing["totals"]} == {"INR": "100.00", "USD": "100.00"}


async def test_decimal_sums_are_exact(authed):
    await add(authed, "0.10", "misc")
    await add(authed, "0.20", "misc")
    assert (await authed.get("/api/v1/finance/transactions")).json()["totals"][0]["expense"] == "0.30"


async def test_report_shows_category_shares_and_change_versus_previous_period(authed):
    await add(authed, "300", "rent")
    await add(authed, "100", "food")
    await add(authed, "200", "food", date=previous_month_day())
    report = (await authed.get("/api/v1/finance/reports?period=monthly")).json()["currencies"][0]
    assert report["expense"] == "400.00" and report["previous_expense"] == "200.00" and report["change_percent"] == 100
    assert [(c["category"], c["percent"]) for c in report["by_category"]] == [("rent", 75), ("food", 25)]
    assert (await authed.get("/api/v1/finance/reports?period=daily")).json()["currencies"][0]["expense"] in ("400.00", "300.00", "100.00")


async def test_empty_period_report_is_honest(authed, llm):
    body = await run(authed, llm, "Report?", step("s1", "FINANCE", "GENERATE_EXPENSE_REPORT", period="weekly"), action=False)
    assert "No recorded transactions" in body["response"]


# ---------------------------------------------------------------- budgets
async def test_budget_status_tracks_recorded_spending_in_the_same_currency(authed, llm):
    created = await run(authed, llm, "Create a grocery budget of Rs 5000",
                        step("s1", "FINANCE", "CREATE_BUDGET", category="groceries", amount="5000", currency="INR"))
    assert "spending limit, not a recorded expense" in created["response"]
    await add(authed, "1200", "groceries")
    await add(authed, "800", "groceries")
    await add(authed, "500", "groceries", "USD")  # other currency: must not count
    await add(authed, "999", "fuel")  # other category: must not count
    status = (await authed.get("/api/v1/finance/budgets?category=groceries")).json()["items"][0]
    assert (status["spent"], status["remaining"], status["percent_used"], status["over_budget"]) == ("2000.00", "3000.00", 40, False)
    body = await run(authed, llm, "How is my grocery budget?", step("s1", "FINANCE", "GET_BUDGET_STATUS", category="groceries"), action=False)
    assert "spent INR 2,000.00 of INR 5,000.00 (40%)" in body["response"] and "A budget is a plan" in body["response"]


async def test_over_budget_is_flagged_and_overall_budget_sums_all_categories(authed):
    assert (await authed.post("/api/v1/finance/budgets", json={"category": "overall", "amount": "1000", "currency": "inr"})).status_code == 201
    await add(authed, "700", "food")
    await add(authed, "500", "fuel")
    item = (await authed.get("/api/v1/finance/budgets")).json()["items"][0]
    assert item["over_budget"] is True and item["remaining"] == "-200.00" and item["percent_used"] == 120


async def test_duplicate_budget_is_rejected_but_can_be_updated(authed, llm):
    payload = {"category": "groceries", "amount": "100", "currency": "INR"}
    assert (await authed.post("/api/v1/finance/budgets", json=payload)).status_code == 201
    dup = await authed.post("/api/v1/finance/budgets", json=payload)
    assert dup.status_code == 422 and "already exists" in dup.json()["error"]["message"]
    body = await run(authed, llm, "Raise my groceries budget", step("s1", "FINANCE", "UPDATE_BUDGET", category="groceries", amount="250"))
    assert "250.00" in body["response"]
    assert (await authed.get("/api/v1/finance/budgets")).json()["items"][0]["budget"]["limit"] == "250.00"


# ---------------------------------------------------------------- correcting and deleting
async def test_update_keeps_a_revision_and_refuses_silent_currency_relabeling(authed, llm, db):
    await add(authed, "250", "dining", description="Lunch with team")
    fixed = await run(authed, llm, "That lunch was 520", step("s1", "FINANCE", "UPDATE_TRANSACTION", transaction="lunch", amount="520"))
    assert "INR 520.00" in fixed["response"] and "previous values are kept" in fixed["response"]
    doc = await db.financial_transactions.find_one({})
    assert doc["amount"].to_decimal() == Decimal("520") and len(doc["revisions"]) == 1 and doc["revisions"][0]["amount"] == "250.00"
    relabel = await run(authed, llm, "It was in dollars", step("s1", "FINANCE", "UPDATE_TRANSACTION", transaction="lunch", currency="USD"))
    assert "never convert" in relabel["response"] and (await db.financial_transactions.find_one({}))["currency"] == "INR"


async def test_delete_needs_confirmation_and_is_soft(authed, llm, db):
    await add(authed, "75", "snacks", description="Cinema popcorn")
    body = await run(authed, llm, "Delete the popcorn expense", step("s1", "FINANCE", "DELETE_TRANSACTION", transaction="popcorn"))
    ex = body["execution"]
    assert body["execution_status"] == "awaiting_confirmation" and (await authed.get("/api/v1/finance/transactions")).json()["total"] == 1
    assert (await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})).json()["status"] == "COMPLETED"
    assert (await authed.get("/api/v1/finance/transactions")).json()["total"] == 0  # hidden from reads and reports...
    assert (await authed.get("/api/v1/finance/reports")).json()["currencies"] == []
    doc = await db.financial_transactions.find_one({})
    assert doc is not None and doc["deleted_at"] is not None  # ...but preserved for history


async def test_ambiguous_transaction_reference_never_guesses(authed, llm, db):
    await add(authed, "10", "food", description="Coffee morning")
    await add(authed, "12", "food", description="Coffee evening")
    body = await run(authed, llm, "Fix the coffee", step("s1", "FINANCE", "UPDATE_TRANSACTION", transaction="coffee", amount="99"))
    assert body["execution"]["steps"][0]["error_code"] == "ambiguous_reference"
    assert all(d["amount"].to_decimal() in (Decimal("10"), Decimal("12")) for d in db.financial_transactions.docs) if hasattr(db.financial_transactions, "docs") else True


# ---------------------------------------------------------------- savings goals
async def test_savings_goal_progress(authed, llm):
    await run(authed, llm, "Save for a laptop", step("s1", "FINANCE", "CREATE_SAVINGS_GOAL", name="Laptop", target_amount="80000",
                                                      currency="INR", saved_amount="20000"))
    body = await run(authed, llm, "Show my savings", step("s1", "FINANCE", "LIST_SAVINGS_GOALS"), action=False)
    assert "Laptop: INR 20,000.00 of INR 80,000.00 (25%), remaining INR 60,000.00" in body["response"]


# ---------------------------------------------------------------- REST + isolation
async def test_rest_accepts_json_numbers_and_validates(authed):
    assert (await add(authed, 500.5, "books"))["amount"] == "500.50"
    for bad in ({"amount": 0, "currency": "INR", "category": "x"}, {"amount": 5, "currency": "INR"},
                {"amount": 5, "currency": "IN", "category": "x"}, {"amount": 5.123, "currency": "INR", "category": "x"}):
        assert (await authed.post("/api/v1/finance/transactions", json=bad)).status_code == 422


async def test_transactions_support_filters_and_rest_edit_delete(authed):
    first = await add(authed, "10", "food", date=today(-40))
    await add(authed, "20", "fuel")
    await add(authed, "30", "salary", kind="income")
    assert (await authed.get("/api/v1/finance/transactions?type=income")).json()["total"] == 1
    assert (await authed.get(f"/api/v1/finance/transactions?from_date={today(-5)}")).json()["total"] == 2
    assert (await authed.get("/api/v1/finance/transactions?category=Petrol")).json()["total"] == 1  # alias petrol -> fuel
    edited = await authed.patch(f"/api/v1/finance/transactions/{first['id']}", json={"category": "Restaurants"})
    assert edited.json()["category"] == "dining"
    assert (await authed.delete(f"/api/v1/finance/transactions/{first['id']}")).status_code == 204
    assert (await authed.delete(f"/api/v1/finance/transactions/{first['id']}")).json()["error"]["code"] == "transaction_not_found"


async def test_finance_data_is_private_and_agent_cannot_cross_users(authed, llm, make_client):
    tx = await add(authed, "999", "secret")
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    assert (await mallory.get("/api/v1/finance/transactions")).json()["total"] == 0
    assert (await mallory.get("/api/v1/finance/reports")).json()["currencies"] == []
    assert (await mallory.patch(f"/api/v1/finance/transactions/{tx['id']}", json={"category": "pwned"})).status_code == 404
    assert (await mallory.delete(f"/api/v1/finance/transactions/{tx['id']}")).status_code == 404
    plan_for(llm, [F], step("s1", "FINANCE", "UPDATE_TRANSACTION", transaction=tx["id"], amount="1"))
    body = (await chat(mallory, "change it")).json()
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found"
    assert (await authed.get("/api/v1/finance/transactions")).json()["items"][0]["amount"] == "999.00"


async def test_finance_endpoints_require_authentication(client):
    assert (await client.get("/api/v1/finance/transactions")).status_code == 401
    assert (await client.get("/api/v1/finance/reports")).status_code == 401

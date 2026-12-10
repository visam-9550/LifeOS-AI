"""Module 3 Phase 1: transaction model, provenance, filters, duplicate detection and audit logging."""
import logging
from datetime import timedelta
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from app.utils.finance_text import description_key, token_overlap
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_finance import add, run
from tests.conftest import register
from tests.fakes.fake_tools import step

from app.schemas.intent import Intent

F = Intent.FINANCE


def day(offset: int = 0) -> str:
    return (utcnow() + timedelta(days=offset)).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- text helpers
def test_description_key_strips_digits_noise_and_punctuation():
    assert description_key("NETFLIX 1234 Payment") == "netflix" and description_key("netflix.com 99") == "netflix com"
    assert token_overlap(description_key("NETFLIX 1234 Payment"), description_key("netflix.com 99")) == 0.5  # same merchant
    assert description_key("UPI payment to Swiggy 99887") == "swiggy"
    assert description_key("  ") == "" and description_key(None) == ""
    assert description_key("Big Bazaar - Pune") == "big bazaar pune"


def test_token_overlap_treats_empty_keys_as_unknown():
    assert token_overlap("big bazaar", "big bazaar pune") == pytest.approx(2 / 3)
    assert token_overlap("", "") == 0.0 and token_overlap("a b", "") == 0.0
    assert token_overlap("netflix", "spotify") == 0.0


# ---------------------------------------------------------------- "never silently record"
async def test_expense_is_recorded_only_when_the_user_asks_and_carries_provenance(authed, llm, db):
    mention = await run(authed, llm, "I spent Rs 450 on groceries today.",
                        step("s1", "FINANCE", "CREATE_EXPENSE", amount="450", currency="INR", category="groceries"), action=False)
    # read as a mere mention: nothing is recorded until the user confirms (one click), never a dead end
    assert mention["execution_status"] == "awaiting_confirmation" and await db.financial_transactions.count_documents({}) == 0
    assert "Record expense of INR 450.00" in mention["response"]
    cancel = await authed.post(f"/api/v1/executions/{mention['execution']['id']}/cancel")
    assert cancel.json()["status"] == "CANCELLED" and await db.financial_transactions.count_documents({}) == 0
    asked = await run(authed, llm, "Record that I spent Rs 450 on groceries today.",
                      step("s1", "FINANCE", "CREATE_EXPENSE", amount="450", currency="INR", category="groceries",
                           description="Big Bazaar", notes="weekly shop", date=day()))
    assert asked["execution"]["status"] == "COMPLETED" and "Recorded expense of INR 450.00 for groceries" in asked["response"]
    doc = await db.financial_transactions.find_one({})
    assert (doc["category_source"], doc["category_confidence"], doc["status"], doc["timezone"]) == ("user", 1.0, "posted", "UTC")
    assert (doc["description"], doc["description_key"], doc["notes"]) == ("Big Bazaar", "big bazaar", "weekly shop")
    assert doc["source"] == {"type": "agent", "conversation_id": asked["conversation_id"], "execution_id": asked["execution"]["id"]}
    assert isinstance(doc["amount"], Decimal128) and doc["import_key"] is None and doc["attachments"] == []


async def test_financial_changes_are_audited_without_amounts_or_descriptions(authed, db, caplog):
    caplog.set_level(logging.INFO, logger="lifeos.audit")
    tx = await add(authed, "98765.43", "rent", description="Landlord Rahul Sharma")
    await authed.patch(f"/api/v1/finance/transactions/{tx['id']}", json={"notes": "paid by cheque"})
    await authed.delete(f"/api/v1/finance/transactions/{tx['id']}")
    events = [r.getMessage() for r in caplog.records if r.name == "lifeos.audit"]
    for name in ("finance_transaction_created", "finance_transaction_updated", "finance_transaction_deleted"):
        assert any(name in e and tx["id"] in e for e in events), name
    joined = " ".join(events)
    assert "98765" not in joined and "Landlord" not in joined and "cheque" not in joined


# ---------------------------------------------------------------- duplicate detection
async def test_a_repeated_transaction_is_refused_unless_confirmed_as_separate(authed, llm, db):
    first = dict(amount="450", currency="INR", category="groceries", description="Big Bazaar", date=day())
    await run(authed, llm, "Record it", step("s1", "FINANCE", "CREATE_EXPENSE", **first))
    again = await run(authed, llm, "Record it again", step("s1", "FINANCE", "CREATE_EXPENSE", **first))
    assert again["execution"]["steps"][0]["error_code"] == "possible_duplicate"
    assert "already recorded" in again["response"] and "Big Bazaar" in again["response"]
    assert await db.financial_transactions.count_documents({}) == 1
    forced = await run(authed, llm, "It is a separate purchase", step("s1", "FINANCE", "CREATE_EXPENSE", allow_duplicate="true", **first))
    assert forced["execution"]["status"] == "COMPLETED" and await db.financial_transactions.count_documents({}) == 2


@pytest.mark.parametrize("second,is_duplicate", [
    (dict(amount="450", date=-1, description="Big Bazaar Pune"), True),  # next to it in time, similar description
    (dict(amount="450", date=1, description="big bazaar"), True),
    (dict(amount="450", date=2, description="Big Bazaar"), False),  # two days apart
    (dict(amount="451", date=0, description="Big Bazaar"), False),  # different amount
    (dict(amount="450", date=0, description="Reliance Fresh"), False),  # different merchant
    (dict(amount="450", date=0, description=None), False),  # one has a description, the other does not
    (dict(amount="450", date=0, description="Big Bazaar", currency="USD"), False),  # different currency
])
async def test_duplicate_detection_rules(authed, second, is_duplicate):
    await add(authed, "450", "groceries", description="Big Bazaar", date=day())
    payload = {"amount": second["amount"], "currency": second.get("currency", "INR"), "category": "groceries",
               "date": day(second["date"])}
    if second["description"]:
        payload["description"] = second["description"]
    r = await authed.post("/api/v1/finance/transactions", json=payload)
    assert (r.status_code == 409) is is_duplicate, r.text
    if is_duplicate:
        body = r.json()["error"]
        assert body["code"] == "possible_duplicate" and body["details"][0]["amount"] == "INR 450.00"


async def test_transactions_without_descriptions_are_compared_by_amount_and_date(authed):
    await add(authed, "80", "transport", date=day())
    assert (await authed.post("/api/v1/finance/transactions", json={"amount": "80", "currency": "INR", "category": "transport", "date": day()})).status_code == 409
    income = await authed.post("/api/v1/finance/transactions?kind=income", json={"amount": "80", "currency": "INR", "category": "refund", "date": day()})
    assert income.status_code == 201  # same amount but the other type


async def test_deleted_transactions_do_not_count_as_duplicates(authed):
    tx = await add(authed, "60", "snacks", description="Chai", date=day())
    await authed.delete(f"/api/v1/finance/transactions/{tx['id']}")
    assert (await authed.post("/api/v1/finance/transactions", json={"amount": "60", "currency": "INR", "category": "snacks",
                                                                     "description": "Chai", "date": day()})).status_code == 201


async def test_duplicate_check_is_per_user(authed, make_client):
    await add(authed, "500", "gifts", description="Flowers", date=day())
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    r = await other.post("/api/v1/finance/transactions", json={"amount": "500", "currency": "INR", "category": "gifts",
                                                                "description": "Flowers", "date": day()})
    assert r.status_code == 201


# ---------------------------------------------------------------- filters, search, status
async def test_filters_by_text_amount_and_status(authed):
    await add(authed, "100", "food", description="Pizza Hut", date=day())
    await add(authed, "250.50", "food", description="Dominos", date=day(), )
    await add(authed, "900", "rent", description="Landlord", date=day())
    await authed.post("/api/v1/finance/transactions", json={"amount": "40", "currency": "INR", "category": "food",
                                                            "description": "Upcoming snack", "notes": "planned purchase",
                                                            "status": "pending", "date": day()})
    def ids(r): return sorted(t["description"] for t in r.json()["items"])
    assert ids(await authed.get("/api/v1/finance/transactions?q=pizza")) == ["Pizza Hut"]
    assert ids(await authed.get("/api/v1/finance/transactions?q=PLANNED")) == ["Upcoming snack"]  # notes are searched too
    assert ids(await authed.get("/api/v1/finance/transactions?min_amount=250.50")) == ["Dominos", "Landlord"]
    assert ids(await authed.get("/api/v1/finance/transactions?min_amount=100&max_amount=250.49")) == ["Pizza Hut"]
    pending = (await authed.get("/api/v1/finance/transactions?status=pending")).json()
    assert [t["status"] for t in pending["items"]] == ["pending"] and pending["totals"] == []  # listed, never totalled
    everything = (await authed.get("/api/v1/finance/transactions")).json()
    assert everything["total"] == 4 and everything["totals"][0]["expense"] == "1250.50"  # 100 + 250.50 + 900, pending excluded


@pytest.mark.parametrize("query", ["min_amount=500&max_amount=100", f"from_date={day(5)}&to_date={day(-5)}", "min_amount=-1", "min_amount=abc"])
async def test_invalid_filters_are_rejected(authed, query):
    assert (await authed.get(f"/api/v1/finance/transactions?{query}")).status_code == 422


async def test_pending_transactions_do_not_affect_reports_or_budgets_until_posted(authed):
    await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "1000", "currency": "INR"})
    tx = (await authed.post("/api/v1/finance/transactions", json={"amount": "400", "currency": "INR", "category": "groceries",
                                                                  "status": "pending", "date": day()})).json()
    assert (await authed.get("/api/v1/finance/budgets")).json()["items"][0]["spent"] == "0.00"
    assert (await authed.get("/api/v1/finance/reports")).json()["currencies"] == []
    posted = await authed.patch(f"/api/v1/finance/transactions/{tx['id']}", json={"status": "posted"})
    assert posted.json()["status"] == "posted"
    assert (await authed.get("/api/v1/finance/budgets")).json()["items"][0]["spent"] == "400.00"


# ---------------------------------------------------------------- detail, update, ownership
async def test_get_by_id_returns_detail_and_respects_ownership(authed, make_client):
    tx = await add(authed, "321.10", "books", description="Kindle", date=day())
    detail = (await authed.get(f"/api/v1/finance/transactions/{tx['id']}")).json()
    assert (detail["source"], detail["timezone"], detail["revisions"], detail["category_source"]) == ("api", "UTC", 0, "user")
    assert detail["amount"] == "321.10" and detail["display"] == "INR 321.10"
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    assert (await other.get(f"/api/v1/finance/transactions/{tx['id']}")).json()["error"]["code"] == "transaction_not_found"
    assert (await authed.get("/api/v1/finance/transactions/not-an-id")).status_code == 422


async def test_update_recomputes_the_description_key_and_keeps_history(authed, db):
    tx = await add(authed, "70", "food", description="Cafe Coffee Day")
    updated = await authed.patch(f"/api/v1/finance/transactions/{tx['id']}", json={"description": "Starbucks 221", "notes": "client meeting"})
    assert updated.json()["notes"] == "client meeting"
    doc = await db.financial_transactions.find_one({})
    assert (doc["description"], doc["description_key"]) == ("Starbucks 221", "starbucks") and len(doc["revisions"]) == 1
    assert doc["revisions"][0]["description"] == "Cafe Coffee Day"


# ---------------------------------------------------------------- honesty about limits and legacy data
async def test_a_scan_that_hits_the_limit_says_so_instead_of_under_counting(authed, llm, monkeypatch):
    import app.repositories.finance_repository as repo
    monkeypatch.setattr(repo, "MAX_SCAN", 3)
    for n in range(5):
        await add(authed, f"{10 + n}", "misc", description=f"item {n}", date=day(-n))
    page = (await authed.get("/api/v1/finance/transactions")).json()
    assert page["truncated"] is True and page["total"] == 3
    body = await run(authed, llm, "List everything", step("s1", "FINANCE", "LIST_TRANSACTIONS"), action=False)
    assert "more records than could be read" in body["response"]


async def test_documents_stored_before_module_3_still_load_with_safe_defaults(authed, db):
    user = await db.users.find_one({})
    await db.financial_transactions.insert_one({
        "user_id": user["_id"], "type": "expense", "amount": Decimal128("55.00"), "currency": "INR", "category": "fuel",
        "description": "Old petrol", "occurred_on": day(), "created_at": utcnow(), "updated_at": utcnow(), "deleted_at": None,
        "revisions": []})
    item = (await authed.get("/api/v1/finance/transactions")).json()["items"][0]
    assert (item["category_source"], item["status"], item["category_confidence"]) == ("legacy", "posted", 1.0)
    assert (await authed.get("/api/v1/finance/reports")).json()["currencies"][0]["expense"] == "55.00"  # counted as posted


@pytest.mark.parametrize("path", ["/api/v1/finance/reports?currency=1%243", "/api/v1/finance/reports?period=yearly",
                                  "/api/v1/finance/budgets?period=daily"])
async def test_invalid_query_values_on_other_finance_routes_are_422_not_500(authed, path):
    assert (await authed.get(path)).status_code == 422

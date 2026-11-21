"""Module 3 Phase 2 end to end: categorization on create, corrections that teach, and custom categories."""
from datetime import timedelta

import pytest

from app.schemas.intent import Intent
from app.services.category_classifier import CategoryGuess
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_finance import add, run
from tests.conftest import register
from tests.fakes.fake_tools import step

TX = "/api/v1/finance/transactions"


def day(offset: int = 0) -> str:
    return (utcnow() + timedelta(days=offset)).strftime("%Y-%m-%d")


async def post(authed, **fields):
    return await authed.post(TX, json={"amount": "100", "currency": "INR", "date": day(), **fields})


# ---------------------------------------------------------------- inference on create
async def test_description_only_is_categorized_by_a_rule_and_the_description_is_preserved(authed, db):
    r = await post(authed, description="Swiggy dinner 4521")
    body = r.json()
    assert r.status_code == 201 and (body["category"], body["subcategory"]) == ("dining", "food_delivery")
    assert (body["category_source"], body["category_confidence"], body["category_recognized"]) == ("rule", 0.85, True)
    assert body["description"] == "Swiggy dinner 4521"  # the original text is never rewritten by categorization
    assert (await db.financial_transactions.find_one({}))["description_key"] == "swiggy dinner"


async def test_a_stated_category_is_never_overridden_by_a_rule(authed):
    body = (await post(authed, description="Swiggy dinner", category="shopping")).json()
    assert (body["category"], body["category_source"], body["category_confidence"]) == ("shopping", "user", 1.0)


async def test_unclear_description_asks_the_user_with_options(authed, db):
    r = await post(authed, description="Mystery payment 77")
    err = r.json()["error"]
    assert r.status_code == 422 and err["code"] == "ambiguous_category" and "Which one is it?" in err["message"]
    assert any(o["slug"] == "groceries" for o in err["details"]) and all(o["slug"] != "salary" for o in err["details"])
    assert await db.financial_transactions.count_documents({}) == 0  # nothing is recorded under a guessed category


async def test_a_confident_llm_suggestion_is_used_and_labelled_as_such(authed, llm):
    llm.generated[CategoryGuess] = CategoryGuess(category="utilities", subcategory="water", confidence=0.95)
    body = (await post(authed, description="Aqua Tech tanker")).json()
    assert (body["category"], body["subcategory"], body["category_source"]) == ("utilities", "water", "llm")
    assert body["category_confidence"] == 0.9  # a model is never recorded as certain


async def test_a_weak_llm_suggestion_still_asks(authed, llm):
    llm.generated[CategoryGuess] = CategoryGuess(category="utilities", confidence=0.4)
    assert (await post(authed, description="Aqua Tech tanker")).status_code == 422


async def test_neither_category_nor_description_is_rejected(authed):
    r = await authed.post(TX, json={"amount": "100", "currency": "INR"})
    assert r.status_code == 422 and "category or a description" in r.json()["error"]["message"]


async def test_income_is_categorized_with_income_rules(authed):
    r = await authed.post(f"{TX}?kind=income", json={"amount": "50000", "currency": "INR", "description": "Salary credited Acme"})
    assert r.status_code == 201 and r.json()["category"] == "salary"
    assert (await post(authed, description="Salary credited Acme 2")).status_code == 422  # as an expense, 'salary' is not a match


async def test_unrecognised_user_category_is_kept_and_flagged(authed):
    body = (await post(authed, category="Pet toys")).json()
    assert (body["category"], body["category_recognized"]) == ("pet toys", False)
    assert (await post(authed, category="Grocery", amount="101")).json()["category_recognized"] is True


# ---------------------------------------------------------------- through the agent
async def test_agent_infers_a_category_or_asks_without_recording_anything(authed, llm, db):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="320", currency="INR", description="Zomato lunch"))
    ok = (await chat(authed, "Record Rs 320 for my Zomato lunch")).json()
    assert ok["execution"]["status"] == "COMPLETED" and "for dining" in ok["response"]
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="55", currency="INR", description="Ramesh uncle"))
    unclear = (await chat(authed, "Record Rs 55 paid to Ramesh uncle")).json()
    assert unclear["execution"]["steps"][0]["error_code"] == "ambiguous_category" and "Which one is it?" in unclear["response"]
    assert await db.financial_transactions.count_documents({}) == 1
    fixed = await run(authed, llm, "It was shopping", step("s1", "FINANCE", "CREATE_EXPENSE", amount="55", currency="INR",
                                                            description="Ramesh uncle", category="shopping"))
    assert fixed["execution"]["status"] == "COMPLETED"


# ---------------------------------------------------------------- learning from corrections
async def test_an_explicit_correction_teaches_future_transactions_but_never_rewrites_history(authed):
    old = (await post(authed, description="Acme Stores", category="shopping", date=day(-3))).json()
    also_old = (await post(authed, description="Acme Stores", category="shopping", amount="200", date=day(-2))).json()
    assert (await authed.get("/api/v1/finance/categories/rules")).json()["items"] == []  # creating teaches nothing
    fix = await authed.patch(f"{TX}/{old['id']}", json={"category": "groceries"})
    assert fix.json()["category"] == "groceries"
    rules = (await authed.get("/api/v1/finance/categories/rules")).json()["items"]
    assert [(r["pattern"], r["category"], r["hits"]) for r in rules] == [("acme stores", "groceries", 1)]
    assert (await authed.get(f"{TX}/{also_old['id']}")).json()["category"] == "shopping"  # history untouched
    future = (await post(authed, description="Acme Stores 77", amount="300")).json()
    assert (future["category"], future["category_source"], future["category_confidence"]) == ("groceries", "learned", 0.95)


async def test_the_user_can_remove_a_learned_rule(authed):
    tx = (await post(authed, description="Acme Stores", category="shopping")).json()
    await authed.patch(f"{TX}/{tx['id']}", json={"category": "groceries"})
    rule = (await authed.get("/api/v1/finance/categories/rules")).json()["items"][0]
    assert (await authed.delete(f"/api/v1/finance/categories/rules/{rule['id']}")).status_code == 204
    assert (await post(authed, description="Acme Stores 9", amount="7")).status_code == 422  # back to asking
    assert (await authed.delete(f"/api/v1/finance/categories/rules/{rule['id']}")).status_code == 404


async def test_a_correction_to_the_same_category_or_an_unrecognised_one_teaches_nothing(authed):
    tx = (await post(authed, description="Acme Stores", category="shopping")).json()
    await authed.patch(f"{TX}/{tx['id']}", json={"category": "shopping"})  # no change
    await authed.patch(f"{TX}/{tx['id']}", json={"category": "my own thing"})  # not in the taxonomy
    await authed.patch(f"{TX}/{tx['id']}", json={"notes": "just a note"})
    assert (await authed.get("/api/v1/finance/categories/rules")).json()["items"] == []


async def test_changing_the_category_clears_a_stale_subcategory(authed):
    tx = (await post(authed, description="Swiggy dinner")).json()
    assert tx["subcategory"] == "food_delivery"
    moved = (await authed.patch(f"{TX}/{tx['id']}", json={"category": "groceries"})).json()
    assert (moved["category"], moved["subcategory"], moved["category_source"]) == ("groceries", None, "user")
    sub = (await authed.patch(f"{TX}/{tx['id']}", json={"category": "dining", "subcategory": "Coffee"})).json()
    assert sub["subcategory"] == "coffee"


async def test_rules_are_private_to_each_user(authed, make_client):
    tx = (await post(authed, description="Acme Stores", category="shopping")).json()
    await authed.patch(f"{TX}/{tx['id']}", json={"category": "groceries"})
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    assert (await other.get("/api/v1/finance/categories/rules")).json()["items"] == []
    assert (await other.post(TX, json={"amount": "9", "currency": "INR", "description": "Acme Stores"})).status_code == 422


# ---------------------------------------------------------------- suggestion preview
async def test_suggest_previews_without_saving(authed, db):
    hit = (await authed.get("/api/v1/finance/categories/suggest?description=Netflix%20renewal")).json()
    assert (hit["category"], hit["subcategory"], hit["source"], hit["needs_clarification"]) == ("entertainment", "subscriptions", "rule", False)
    miss = (await authed.get("/api/v1/finance/categories/suggest?description=Mystery%2077")).json()
    assert miss["needs_clarification"] is True and miss["category"] is None and miss["options"]
    as_income = (await authed.get("/api/v1/finance/categories/suggest?description=Salary%20credited&type=income")).json()
    assert as_income["category"] == "salary"
    assert await db.financial_transactions.count_documents({}) == 0 and await db.category_rules.count_documents({}) == 0
    assert (await authed.get("/api/v1/finance/categories/suggest")).status_code == 422


# ---------------------------------------------------------------- custom categories over REST
async def test_custom_category_lifecycle(authed):
    created = await authed.post("/api/v1/finance/categories", json={"name": "Pet care"})
    assert created.status_code == 201 and created.json()["slug"] == "pet_care" and created.json()["system"] is False
    sub = await authed.post("/api/v1/finance/categories", json={"name": "Vet visits", "parent": "Pet care"})
    assert sub.json()["parent_slug"] == "pet_care"
    tx = (await post(authed, category="Pet Care", description="Kibble")).json()
    assert (tx["category"], tx["category_recognized"]) == ("pet_care", True)
    listing = (await authed.get("/api/v1/finance/categories")).json()["items"]
    mine = next(c for c in listing if c["slug"] == "pet_care")
    assert [s["slug"] for s in mine["subcategories"]] == ["vet_visits"] and next(c for c in listing if c["slug"] == "dining")["system"]
    assert (await authed.patch("/api/v1/finance/categories/pet_care", json={"name": "Pets"})).json()["name"] == "Pets"
    assert (await authed.delete("/api/v1/finance/categories/pet_care")).json()["error"]["code"] == "category_in_use"  # has a child
    await authed.delete("/api/v1/finance/categories/vet_visits")
    assert (await authed.delete("/api/v1/finance/categories/pet_care")).json()["error"]["code"] == "category_in_use"  # has a transaction
    await authed.delete(f"{TX}/{tx['id']}")
    assert (await authed.delete("/api/v1/finance/categories/pet_care")).status_code == 204


async def test_category_endpoints_validate_and_protect_builtins(authed):
    assert (await authed.post("/api/v1/finance/categories", json={"name": "Groceries"})).status_code == 422
    assert (await authed.post("/api/v1/finance/categories", json={"name": ""})).status_code == 422
    assert (await authed.post("/api/v1/finance/categories", json={"name": "x", "kind": "weird"})).status_code == 422
    assert (await authed.patch("/api/v1/finance/categories/groceries", json={"name": "Food"})).status_code == 422
    assert (await authed.delete("/api/v1/finance/categories/groceries")).status_code == 422
    assert (await authed.delete("/api/v1/finance/categories/never_existed")).status_code == 404
    income_only = (await authed.get("/api/v1/finance/categories?kind=income")).json()["items"]
    assert {c["slug"] for c in income_only} >= {"salary", "business_income", "other"} and "groceries" not in {c["slug"] for c in income_only}


async def test_custom_categories_are_private_and_names_can_repeat_across_users(authed, make_client):
    await authed.post("/api/v1/finance/categories", json={"name": "Pet care"})
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    assert "pet_care" not in {c["slug"] for c in (await other.get("/api/v1/finance/categories")).json()["items"]}
    assert (await other.delete("/api/v1/finance/categories/pet_care")).status_code == 404
    assert (await other.post("/api/v1/finance/categories", json={"name": "Pet care"})).status_code == 201


async def test_categories_can_be_created_and_listed_through_the_agent(authed, llm):
    created = await run(authed, llm, "Add a Gym category", step("s1", "FINANCE", "CREATE_CATEGORY", name="Gym", parent="healthcare"))
    assert "Created subcategory 'Gym' under 'healthcare'." in created["response"]
    listed = await run(authed, llm, "What categories exist?", step("s1", "FINANCE", "LIST_CATEGORIES"), action=False)
    assert "Healthcare (Gym)" in listed["response"]  # the new subcategory appears under its built-in parent


# ---------------------------------------------------------------- one vocabulary across transactions, budgets and reports
async def test_synonyms_line_up_across_budgets_transactions_and_reports(authed):
    budget = (await authed.post("/api/v1/finance/budgets", json={"category": "Grocery", "amount": "1000", "currency": "INR"})).json()
    assert budget["category"] == "groceries"
    await add(authed, "250", "Food and groceries")
    await post(authed, description="BigBasket order", amount="150")
    status = (await authed.get("/api/v1/finance/budgets?category=grocery")).json()["items"][0]
    assert (status["spent"], status["percent_used"]) == ("400.00", 40)
    report = (await authed.get("/api/v1/finance/reports?category=GROCERIES")).json()["currencies"][0]
    assert report["expense"] == "400.00"


@pytest.mark.parametrize("method,path", [("get", "/api/v1/finance/categories"), ("post", "/api/v1/finance/categories"),
                                         ("get", "/api/v1/finance/categories/suggest?description=x"),
                                         ("get", "/api/v1/finance/categories/rules")])
async def test_category_endpoints_require_authentication(client, method, path):
    kwargs = {"json": {"name": "x"}} if method == "post" else {}
    assert (await getattr(client, method)(path, **kwargs)).status_code == 401

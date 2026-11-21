"""Module 3 Phase 9: security. Another user's ids must behave as if they do not exist, on every finance route."""
import pytest

from tests.api.test_finance_statements import SAMPLE, extracted
from tests.conftest import register

F = "/api/v1/finance"


async def seed_alice(client):
    tx = (await client.post(f"{F}/transactions?kind=expense", json={"amount": "450.00", "currency": "INR", "category": "groceries", "description": "Alice private shop"})).json()
    budget = (await client.post(f"{F}/budgets", json={"category": "groceries", "amount": "5000", "currency": "INR", "period": "monthly"})).json()
    goal = (await client.post(f"{F}/goals", json={"name": "Alice trip", "target_amount": "9000", "currency": "INR"})).json()
    cat = (await client.post(f"{F}/categories", json={"name": "Alice hobby", "kind": "expense"})).json()
    stmt = await extracted(client)
    return {"tx": tx["id"], "budget": budget["id"], "goal": goal["id"], "cat": cat["slug"], "stmt": stmt["id"]}


@pytest.fixture
async def two_users(authed, make_client):
    ids = await seed_alice(authed)
    bob = await make_client()
    assert (await register(bob, email="bob@example.com", name="Bob Example")).status_code == 201
    return authed, bob, ids


async def test_other_users_ids_are_not_found_on_every_item_route(two_users):
    _, bob, i = two_users
    S = f"{F}/statements/{i['stmt']}"
    calls = [
        ("GET", f"{F}/transactions/{i['tx']}", None), ("PATCH", f"{F}/transactions/{i['tx']}", {"notes": "x"}), ("DELETE", f"{F}/transactions/{i['tx']}", None),
        ("PATCH", f"{F}/budgets/{i['budget']}", {"amount": "1"}), ("GET", f"{F}/budgets/{i['budget']}/history", None),
        ("PATCH", f"{F}/goals/{i['goal']}", {"name": "x"}), ("POST", f"{F}/goals/{i['goal']}/contributions", {"amount": "10"}),
        ("PATCH", f"{F}/categories/{i['cat']}", {"name": "stolen"}), ("DELETE", f"{F}/categories/{i['cat']}", None),
        ("GET", S, None), ("GET", f"{S}/rows", None), ("POST", f"{S}/extract", None), ("POST", f"{S}/review", {"updates": [], "approve_all_valid": True}),
        ("POST", f"{S}/import", None), ("POST", f"{S}/rollback", None), ("DELETE", S, None),
    ]
    for method, url, body in calls:
        r = await bob.request(method, url, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code, r.text)


async def test_other_users_data_never_appears_in_lists_or_analytics(two_users):
    alice, bob, _ = two_users
    assert (await bob.get(f"{F}/transactions")).json()["total"] == 0
    assert (await bob.get(f"{F}/budgets")).json()["items"] == []
    assert (await bob.get(f"{F}/goals?include_completed=true")).json()["items"] == []
    assert (await bob.get(f"{F}/statements")).json()["total"] == 0
    assert "Alice" not in (await bob.get(f"{F}/categories")).text
    assert (await bob.get(f"{F}/transactions?q=Alice")).json()["total"] == 0
    summary = (await bob.get(f"{F}/analytics/summary?period=month")).json()
    assert summary["currencies"] == [] and summary["coverage"]["has_data"] is False
    assert (await bob.get(f"{F}/analytics/insights?period=month")).json()["insights"] == []
    # And Alice still sees her own data untouched by Bob's attempts.
    assert (await alice.get(f"{F}/transactions")).json()["total"] == 1


async def test_bobs_failed_attempts_changed_nothing_for_alice(two_users):
    alice, bob, i = two_users
    await bob.delete(f"{F}/transactions/{i['tx']}")
    await bob.patch(f"{F}/budgets/{i['budget']}", json={"amount": "1"})
    await bob.delete(f"{F}/statements/{i['stmt']}")
    tx = (await alice.get(f"{F}/transactions/{i['tx']}")).json()
    assert tx["amount"] == "450.00"
    assert (await alice.get(f"{F}/budgets")).json()["items"][0]["budget"]["limit"] == "5000.00"
    assert (await alice.get(f"{F}/statements/{i['stmt']}")).status_code == 200


@pytest.mark.parametrize("method,url", [
    ("GET", f"{F}/transactions"), ("POST", f"{F}/transactions?kind=expense"), ("GET", f"{F}/budgets"), ("GET", f"{F}/goals"),
    ("GET", f"{F}/statements"), ("POST", f"{F}/statements"), ("GET", f"{F}/analytics/summary?period=month"), ("GET", f"{F}/categories"),
])
async def test_finance_routes_require_login(client, method, url):
    r = await client.request(method, url)
    assert r.status_code == 401


async def test_writes_require_the_csrf_token(authed):
    r = await authed.post(f"{F}/transactions?kind=expense", json={"amount": "5.00", "currency": "INR", "category": "x"}, csrf=False)
    assert r.status_code in (401, 403)
    assert (await authed.get(f"{F}/transactions")).json()["total"] == 0


async def test_malformed_ids_and_injection_style_input_are_rejected_not_executed(authed):
    for bad in ["not-an-id", "%7B%22%24ne%22%3Anull%7D", "..%2f..%2fetc"]:
        r = await authed.get(f"{F}/transactions/{bad}")
        assert r.status_code in (404, 422), (bad, r.status_code)
    r = await authed.get(f"{F}/transactions", params={"q": '{"$ne": null}', "category": {"$ne": "x"}.__str__()})
    assert r.status_code == 200 and r.json()["total"] == 0
    r = await authed.post(f"{F}/transactions?kind=expense", json={"amount": {"$gt": 0}, "currency": "INR", "category": "x"})
    assert r.status_code == 422


async def test_errors_do_not_leak_internals(two_users):
    _, bob, i = two_users
    r = await bob.get(f"{F}/statements/{i['stmt']}")
    text = r.text.lower()
    assert r.status_code == 404
    for word in ("traceback", "alice", "mongo", "user_id", "stack"):
        assert word not in text


def test_sample_statement_is_synthetic():
    assert "ACME" in SAMPLE  # guards against real bank data ever being pasted into fixtures

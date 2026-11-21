"""Module 3 Phase 6: savings goals (clock frozen at Saturday 21 Nov 2026). Tracking only: nothing here moves money."""
import asyncio
from datetime import datetime, timezone
from decimal import ROUND_UP, Decimal

import pytest
from bson.decimal128 import Decimal128

from app.schemas.intent import Intent
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_finance import run
from tests.conftest import register
from tests.fakes.fake_tools import step

G = "/api/v1/finance/goals"
NOW = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    import app.utils.periods as periods
    monkeypatch.setattr(periods, "utcnow", lambda: NOW)


async def goal(authed, **extra):
    payload = {"name": "Laptop", "target_amount": "60000", "currency": "INR", **extra}
    r = await authed.post(G, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


async def contribute(authed, gid, amount, on="2026-11-20", **extra):
    r = await authed.post(f"{G}/{gid}/contributions", json={"amount": amount, "date": on, **extra})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- basics and estimates
async def test_a_new_goal_shows_its_progress_and_what_it_cannot_know(authed):
    body = await goal(authed, saved_amount="15000")
    assert (body["target"], body["saved"], body["remaining"], body["percent"], body["status"]) == ("60000.00", "15000.00", "45000.00", 25, "active")
    assert body["monthly_needed"] is None and body["days_left"] is None and body["on_track"] is None
    assert any("target date" in n for n in body["notes"])  # no date: an estimate is impossible, and it says so


async def test_the_monthly_estimate_rounds_up_so_paying_it_reaches_the_target(authed):
    body = await goal(authed, target_date="2027-05-21", saved_amount="1000")
    expected = (Decimal(59000) / (Decimal(181) / Decimal("30.4375"))).quantize(Decimal("0.01"), ROUND_UP)
    assert body["days_left"] == 181 and body["monthly_needed"] == str(expected) and Decimal(body["monthly_needed"]) * 5 < Decimal(59000)
    assert Decimal(body["monthly_needed"]) * Decimal(181) / Decimal("30.4375") >= Decimal(59000)  # never short of the target


async def test_under_a_month_left_the_whole_remainder_is_due(authed):
    body = await goal(authed, name="Trip", target_amount="1000", target_date="2026-12-05")
    assert body["days_left"] == 14 and body["monthly_needed"] == "1000.00"


async def test_a_goal_past_its_date_is_overdue_with_no_invented_estimate(authed):
    body = await goal(authed, target_date="2026-11-01", saved_amount="100")
    assert body["overdue"] is True and body["monthly_needed"] is None and body["days_left"] < 0
    assert any("target date has passed" in n for n in body["notes"])


@pytest.mark.parametrize("payload", [{"name": ""}, {"target_amount": "0"}, {"target_amount": "-5"}, {"currency": "RUPEES"},
                                     {"target_date": "next year"}, {"saved_amount": "-1"}, {"target_amount": "10.999"}])
async def test_invalid_goals_are_rejected(authed, payload):
    r = await authed.post(G, json={"name": "X", "target_amount": "100", "currency": "INR", **payload})
    assert r.status_code == 422


# ---------------------------------------------------------------- contributions
async def test_contributions_accumulate_and_are_recorded_with_notes(authed, db):
    gid = (await goal(authed))["id"]
    await contribute(authed, gid, "5000.50", note="  bonus   month ")
    body = await contribute(authed, gid, "2500")
    assert (body["saved"], body["remaining"], body["percent"], body["contributions"]) == ("7500.50", "52499.50", 12, 2)
    doc = await db.savings_goals.find_one({})
    assert [(c["amount"], c["date"], c["note"]) for c in doc["contributions"]] == [("5000.50", "2026-11-20", "bonus month"), ("2500.00", "2026-11-20", None)]


async def test_a_contribution_without_a_date_uses_the_users_today(authed, db):
    await authed.patch("/api/v1/users/me", json={"preferences": {"timezone": "Asia/Kolkata"}})
    gid = (await goal(authed))["id"]
    await authed.post(f"{G}/{gid}/contributions", json={"amount": "10"})
    assert (await db.savings_goals.find_one({}))["contributions"][0]["date"] == "2026-11-21"


async def test_simultaneous_contributions_are_all_kept(authed):
    gid = (await goal(authed))["id"]
    results = await asyncio.gather(*[authed.post(f"{G}/{gid}/contributions", json={"amount": "100", "date": "2026-11-20"}) for _ in range(5)])
    assert all(r.status_code == 201 for r in results)
    assert (await authed.get(G)).json()["items"][0]["saved"] == "500.00" and (await authed.get(G)).json()["items"][0]["contributions"] == 5


@pytest.mark.parametrize("payload", [{"amount": "0"}, {"amount": "-5"}, {"amount": "1.234"}, {"amount": "10", "date": "yesterday"}, {}])
async def test_invalid_contributions_are_rejected(authed, payload):
    gid = (await goal(authed))["id"]
    assert (await authed.post(f"{G}/{gid}/contributions", json=payload)).status_code == 422


# ---------------------------------------------------------------- completion
async def test_reaching_the_target_completes_the_goal_and_closes_it_to_contributions(authed, db):
    gid = (await goal(authed, target_amount="1000", saved_amount="900"))["id"]
    done = await contribute(authed, gid, "100")
    assert (done["status"], done["percent"], done["remaining"]) == ("completed", 100, "0.00")
    assert (await db.savings_goals.find_one({}))["completed_at"] is not None
    refused = await authed.post(f"{G}/{gid}/contributions", json={"amount": "10"})
    assert refused.status_code == 422 and "completed" in refused.json()["error"]["message"]
    assert (await authed.get(G)).json()["items"] == []  # completed goals are hidden by default
    assert (await authed.get(f"{G}?include_completed=true")).json()["items"][0]["status"] == "completed"


async def test_overshooting_is_capped_at_100_percent(authed):
    gid = (await goal(authed, target_amount="1000"))["id"]
    body = await contribute(authed, gid, "1500")
    assert (body["percent"], body["remaining"], body["saved"], body["status"]) == (100, "0.00", "1500.00", "completed")


async def test_a_completed_goal_needs_a_higher_target_to_reopen(authed):
    gid = (await goal(authed, target_amount="1000", saved_amount="1000"))["id"]
    assert (await authed.get(f"{G}?include_completed=true")).json()["items"][0]["status"] == "completed"
    stuck = await authed.patch(f"{G}/{gid}", json={"status": "active"})
    assert stuck.status_code == 422 and "Raise the target" in stuck.json()["error"]["message"]
    reopened = await authed.patch(f"{G}/{gid}", json={"status": "active", "target_amount": "2000"})
    assert (reopened.json()["status"], reopened.json()["percent"]) == ("active", 50)
    assert (await contribute(authed, gid, "100"))["saved"] == "1100.00"


async def test_lowering_the_target_below_what_is_saved_completes_it(authed):
    gid = (await goal(authed, saved_amount="5000"))["id"]
    assert (await authed.patch(f"{G}/{gid}", json={"target_amount": "4000"})).json()["status"] == "completed"


async def test_goals_can_be_marked_complete_or_cancelled_by_the_user(authed, db):
    gid = (await goal(authed))["id"]
    assert (await authed.patch(f"{G}/{gid}", json={"status": "cancelled"})).json()["status"] == "cancelled"
    assert (await db.savings_goals.find_one({}))["completed_at"] is None
    refused = await authed.post(f"{G}/{gid}/contributions", json={"amount": "10"})
    assert refused.status_code == 422 and "cancelled" in refused.json()["error"]["message"]
    done = await authed.patch(f"{G}/{gid}", json={"status": "completed"})
    assert done.json()["status"] == "completed" and (await db.savings_goals.find_one({}))["completed_at"] is not None


# ---------------------------------------------------------------- updates
async def test_update_name_target_and_date(authed):
    gid = (await goal(authed, target_date="2027-05-21"))["id"]
    body = (await authed.patch(f"{G}/{gid}", json={"name": "  New   laptop ", "target_amount": "70000", "target_date": "2027-08-01"})).json()
    assert (body["name"], body["target"], body["target_date"]) == ("New laptop", "70000.00", "2027-08-01")
    cleared = (await authed.patch(f"{G}/{gid}", json={"clear_target_date": True})).json()
    assert cleared["target_date"] is None and cleared["monthly_needed"] is None


@pytest.mark.parametrize("payload", [{}, {"clear_target_date": False}, {"target_date": "2027-01-01", "clear_target_date": True},
                                     {"target_amount": "0"}, {"status": "paused"}, {"name": ""}])
async def test_invalid_updates_are_rejected(authed, payload):
    gid = (await goal(authed))["id"]
    assert (await authed.patch(f"{G}/{gid}", json=payload)).status_code == 422


# ---------------------------------------------------------------- on track or not (only when it can be judged)
async def test_on_track_is_judged_from_recent_contributions(authed):
    ahead = (await goal(authed, name="Ahead", target_date="2027-05-21"))["id"]
    behind = (await goal(authed, name="Behind", target_date="2027-05-21"))["id"]
    stale = (await goal(authed, name="Stale", target_date="2027-05-21"))["id"]
    await contribute(authed, ahead, "36000", on="2026-10-30")  # 12,000 a month over the last 90 days: more than needed
    await contribute(authed, behind, "3000", on="2026-10-30")  # 1,000 a month: far too little
    await contribute(authed, stale, "30000", on="2026-01-01")  # long ago: nothing in the last 90 days
    items = {i["name"]: i for i in (await authed.get(G)).json()["items"]}
    assert (items["Ahead"]["on_track"], items["Ahead"]["recent_monthly_average"]) == (True, "12000.00")
    assert (items["Behind"]["on_track"], items["Behind"]["recent_monthly_average"]) == (False, "1000.00")
    assert (items["Stale"]["on_track"], items["Stale"]["recent_monthly_average"]) == (False, "0.00")


async def test_without_a_history_or_a_date_it_is_unknown_not_no(authed):
    no_history = await goal(authed, name="A", target_date="2027-05-21")
    assert no_history["on_track"] is None and any("No contributions are recorded yet" in n for n in no_history["notes"])
    gid = (await goal(authed, name="B"))["id"]
    no_date = await contribute(authed, gid, "100")
    assert no_date["on_track"] is None and no_date["recent_monthly_average"] == "33.33"


# ---------------------------------------------------------------- compatibility, ownership, agent
async def test_goals_stored_before_module_3_still_load(authed, db):
    user = await db.users.find_one({})
    await db.savings_goals.insert_one({"user_id": user["_id"], "name": "Old goal", "currency": "INR", "target_amount": Decimal128("500.00"),
                                       "saved_amount": Decimal128("125.00"), "target_date": None, "created_at": utcnow(), "updated_at": utcnow()})
    item = (await authed.get(G)).json()["items"][0]
    assert (item["name"], item["status"], item["saved"], item["percent"], item["contributions"]) == ("Old goal", "active", "125.00", 25, 0)


async def test_goals_are_private_to_each_user(authed, make_client):
    gid = (await goal(authed))["id"]
    other = await make_client()
    await register(other, "other@example.com", "Other O")
    assert (await other.get(G)).json()["items"] == []
    for method, url, kw in [("patch", f"{G}/{gid}", {"json": {"name": "pwned"}}),
                            ("post", f"{G}/{gid}/contributions", {"json": {"amount": "5"}})]:
        r = await getattr(other, method)(url, **kw)
        assert r.status_code == 404 and r.json()["error"]["code"] == "goal_not_found"
    assert (await authed.get(G)).json()["items"][0]["saved"] == "0.00"


async def test_goal_endpoints_validate_ids_and_require_authentication(authed, make_client):
    assert (await authed.patch(f"{G}/nope", json={"name": "x"})).status_code == 422
    anon = await make_client()
    assert (await anon.get(G)).status_code == 401 and (await anon.post(G, json={})).status_code == 401


async def test_the_agent_records_contributions_but_never_moves_money(authed, llm):
    gid = (await goal(authed, target_amount="1000", saved_amount="400", target_date="2027-05-21"))["id"]
    added = await run(authed, llm, "I put aside Rs 200 for my laptop", step("s1", "FINANCE", "ADD_TO_SAVINGS_GOAL", goal="laptop", amount="200"))
    assert "Recorded. Laptop: INR 600.00 of INR 1,000.00 (60%)" in added["response"] and "no money was moved" in added["response"]
    finished = await run(authed, llm, "Add 400 more", step("s1", "FINANCE", "ADD_TO_SAVINGS_GOAL", goal="laptop", amount="400"))
    assert "Goal reached!" in finished["response"]
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "TRANSFER_MONEY", goal=gid, amount="500"))
    refused = (await chat(authed, "Transfer 500 from my bank to my laptop fund")).json()
    assert refused["execution"]["error_code"] == "unsupported_action"  # there is no way to move money


async def test_the_agent_can_update_and_list_goals(authed, llm):
    await goal(authed, target_date="2027-05-21", saved_amount="3000")
    updated = await run(authed, llm, "Change my laptop target to 80000", step("s1", "FINANCE", "UPDATE_SAVINGS_GOAL", goal="laptop", target_amount="80000"))
    assert "Updated savings goal. Laptop: INR 3,000.00 of INR 80,000.00 (3%)" in updated["response"] and "a month is needed" in updated["response"]
    nothing = await run(authed, llm, "Change it", step("s1", "FINANCE", "UPDATE_SAVINGS_GOAL", goal="laptop"))
    assert nothing["execution"]["error_code"] == "tool_validation_failed"
    listed = await run(authed, llm, "My goals?", step("s1", "FINANCE", "LIST_SAVINGS_GOALS"), action=False)
    assert "Laptop: INR 3,000.00 of INR 80,000.00 (3%), remaining INR 77,000.00" in listed["response"]

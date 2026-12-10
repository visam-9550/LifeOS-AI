"""Cross-agent scenarios from the Module 2 brief, run end to end with the real Finance and Planner tools."""
import zoneinfo

from app.schemas.intent import Intent
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.fakes.fake_tools import step

F, P = Intent.FINANCE, Intent.PLANNER


def budget_and_reminder(llm):
    plan_for(llm, [F, P],
             step("a", "FINANCE", "CREATE_BUDGET", category="groceries", amount="5000", currency="INR"),
             step("b", "PLANNER", "CREATE_REMINDER", ["a"], message="Review grocery budget", frequency="weekly", day="Sunday",
                  at_time="10:00"))


async def test_scenario_9_budget_and_weekly_reminder_with_dependencies_and_independent_verification(authed, llm, db):
    """'Create a grocery budget of Rs 5,000 and remind me to review it every Sunday.'"""
    await authed.patch("/api/v1/users/me", json={"preferences": {"timezone": "Asia/Kolkata"}})
    budget_and_reminder(llm)
    body = (await chat(authed, "Create a grocery budget of Rs 5,000 and remind me to review it every Sunday.")).json()
    ex = body["execution"]
    assert body["execution_status"] == "executed" and ex["status"] == "COMPLETED" and not ex["requires_confirmation"]
    assert [(s["step_id"], s["agent"], s["action"], s["status"], s["depends_on"]) for s in ex["steps"]] == [
        ("step_1", "FINANCE", "CREATE_BUDGET", "SUCCEEDED", []), ("step_2", "PLANNER", "CREATE_REMINDER", "SUCCEEDED", ["step_1"])]
    # each result is independently verified against its own persisted record
    budget = await db.budgets.find_one({})
    assert (budget["category"], budget["currency"], budget["period"], str(budget["amount"].to_decimal())) == ("groceries", "INR", "monthly", "5000.00")
    reminder = await db.reminders.find_one({})
    local = reminder["next_run_at"].astimezone(zoneinfo.ZoneInfo("Asia/Kolkata"))
    assert (reminder["frequency"], reminder["timezone"], local.strftime("%A %H:%M")) == ("weekly", "Asia/Kolkata", "Sunday 10:00")
    assert "spending limit, not a recorded expense" in body["response"]
    assert "Notifications are not active yet" in body["response"]  # honest about reminders not alerting yet
    assert await db.financial_transactions.count_documents({}) == 0  # a budget is a plan: no transaction was fabricated


async def test_scenario_9_when_the_budget_fails_the_dependent_reminder_is_skipped(authed, llm, db):
    assert (await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "100", "currency": "INR"})).status_code == 201
    budget_and_reminder(llm)  # the same budget already exists -> step 1 fails
    body = (await chat(authed, "Create a grocery budget of Rs 5,000 and remind me to review it every Sunday.")).json()
    states = {s["step_id"]: s["status"] for s in body["execution"]["steps"]}
    assert states == {"step_1": "FAILED", "step_2": "SKIPPED"} and body["execution"]["status"] == "FAILED"
    assert await db.reminders.count_documents({}) == 0  # no reminder about a budget that was never created
    assert "already exists" in body["response"]


async def test_scenario_9_is_replayed_safely(authed, llm, db):
    budget_and_reminder(llm)
    first = await chat(authed, "Budget and reminder", client_request_id="scenario-9-req")
    cid = first.json()["conversation_id"]
    second = await chat(authed, "Budget and reminder", cid, client_request_id="scenario-9-req")
    assert second.json()["message_id"] == first.json()["message_id"]
    assert await db.budgets.count_documents({}) == 1 and await db.reminders.count_documents({}) == 1


async def test_a_mixed_request_executes_the_available_part_and_names_the_rest(authed, llm, db):
    # Research has no tools without a web search key (as in tests), so only the finance part runs and the reply names the rest
    plan_for(llm, [Intent.RESEARCH, F], step("a", "FINANCE", "CREATE_EXPENSE", amount="2500", currency="INR", category="shopping"))
    body = (await chat(authed, "Research the best kettles and record Rs 2500 shopping expense.")).json()
    assert body["execution"]["status"] == "COMPLETED" and await db.financial_transactions.count_documents({}) == 1
    assert "Not available yet, so not done: Research Agent." in body["response"]

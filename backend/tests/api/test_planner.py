"""Planner agent (real tools, real persistence) through chat and REST."""
from datetime import timedelta

import pytest

from app.schemas.intent import Intent
from app.utils.time import utcnow
from tests.api.test_execution import plan_for
from tests.api.test_assistant import chat
from tests.conftest import register
from tests.fakes.fake_tools import step

P = Intent.PLANNER


def day(offset: int) -> str:
    return (utcnow() + timedelta(days=offset)).strftime("%Y-%m-%d")


async def run(authed, llm, text, *steps, action=True):
    plan_for(llm, [P], *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


async def set_timezone(client, name="Asia/Kolkata"):
    r = await client.patch("/api/v1/users/me", json={"preferences": {"timezone": name}})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- timezone preference
async def test_timezone_preference_defaults_validates_and_persists(authed):
    assert (await authed.get("/api/v1/users/me")).json()["preferences"]["timezone"] == "UTC"
    assert (await authed.patch("/api/v1/users/me", json={"preferences": {"timezone": "Mars/Base"}})).status_code == 422
    await set_timezone(authed)
    assert (await authed.get("/api/v1/users/me")).json()["preferences"]["timezone"] == "Asia/Kolkata"


# ---------------------------------------------------------------- tasks through chat
async def test_create_task_through_chat_persists_with_the_users_timezone(authed, llm, db):
    await set_timezone(authed)
    body = await run(authed, llm, "Create a task to finish my project tomorrow.",
                     step("s1", "PLANNER", "CREATE_TASK", title="Finish my project", due_date=day(1), priority="High"))
    assert body["execution_status"] == "executed" and "Created task 'Finish my project'" in body["response"]
    doc = (await db.tasks.find_one({}))
    assert doc["title"] == "Finish my project" and doc["priority"] == "high" and doc["status"] == "open"
    assert doc["due_date_only"] is True
    assert doc["due_at"].isoformat().endswith("+00:00") and doc["history"][0]["action"] == "created"
    listing = (await authed.get("/api/v1/tasks")).json()
    assert listing["total"] == 1 and listing["items"][0]["due"].endswith(("2026", "2027", "2028", "2029", "2030"))


async def test_complete_task_by_words_from_its_title(authed, llm):
    await run(authed, llm, "Add task", step("s1", "PLANNER", "CREATE_TASK", title="Write quarterly report"))
    body = await run(authed, llm, "Done with the report", step("s1", "PLANNER", "COMPLETE_TASK", task="quarterly"))
    assert "Marked 'Write quarterly report' as done." in body["response"]
    assert (await authed.get("/api/v1/tasks?status=done")).json()["total"] == 1
    again = await run(authed, llm, "Done again", step("s1", "PLANNER", "COMPLETE_TASK", task="quarterly"))
    assert again["execution"]["status"] == "COMPLETED"  # completing twice is idempotent


async def test_ambiguous_or_unknown_task_reference_never_guesses(authed, llm):
    await run(authed, llm, "t1", step("s1", "PLANNER", "CREATE_TASK", title="Email Rahul"))
    await run(authed, llm, "t2", step("s1", "PLANNER", "CREATE_TASK", title="Email Priya"))
    ambiguous = await run(authed, llm, "Complete the email task", step("s1", "PLANNER", "COMPLETE_TASK", task="email"))
    assert ambiguous["execution"]["steps"][0]["error_code"] == "ambiguous_reference"
    assert "Email Rahul" in ambiguous["response"] and "Email Priya" in ambiguous["response"]
    assert (await authed.get("/api/v1/tasks?status=done")).json()["total"] == 0
    missing = await run(authed, llm, "Complete nothing", step("s1", "PLANNER", "COMPLETE_TASK", task="gardening"))
    assert missing["execution"]["steps"][0]["error_code"] == "record_not_found"


async def test_reference_text_is_never_treated_as_a_pattern(authed, llm):
    await run(authed, llm, "t1", step("s1", "PLANNER", "CREATE_TASK", title="Pay rent"))
    body = await run(authed, llm, "Complete .*", step("s1", "PLANNER", "COMPLETE_TASK", task=".*"))
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found"
    assert (await authed.get("/api/v1/tasks?status=done")).json()["total"] == 0


async def test_update_task_changes_only_the_given_fields_and_records_history(authed, llm, db):
    await run(authed, llm, "t", step("s1", "PLANNER", "CREATE_TASK", title="Buy gift", priority="low"))
    body = await run(authed, llm, "Make the gift task urgent",
                     step("s1", "PLANNER", "UPDATE_TASK", task="gift", priority="high"))
    assert body["execution"]["status"] == "COMPLETED"
    doc = await db.tasks.find_one({})
    assert doc["priority"] == "high" and doc["title"] == "Buy gift"
    assert [h["action"] for h in doc["history"]] == ["created", "updated"] and doc["history"][1]["fields"] == ["priority"]


async def test_delete_task_needs_confirmation_then_removes_exactly_that_task(authed, llm, db):
    await run(authed, llm, "t1", step("s1", "PLANNER", "CREATE_TASK", title="Old chore"))
    await run(authed, llm, "t2", step("s1", "PLANNER", "CREATE_TASK", title="Keep me"))
    body = await run(authed, llm, "Delete the old chore task", step("s1", "PLANNER", "DELETE_TASK", task="old chore"))
    ex = body["execution"]
    assert body["execution_status"] == "awaiting_confirmation" and await db.tasks.count_documents({}) == 2
    done = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert done.json()["status"] == "COMPLETED"
    assert [t["title"] for t in (await authed.get("/api/v1/tasks")).json()["items"]] == ["Keep me"]


async def test_upcoming_tasks_report_overdue_separately(authed, llm):
    for title, offset in [("Late filing", -2), ("Soon", 2), ("Far away", 30)]:
        assert (await authed.post("/api/v1/tasks", json={"title": title, "due_date": day(offset)})).status_code == 201
    body = await run(authed, llm, "What's due?", step("s1", "PLANNER", "GET_UPCOMING_TASKS", days="7"), action=False)
    text = body["response"]
    assert "Overdue:" in text and "Late filing" in text and "OVERDUE" in text
    assert "Soon" in text and "Far away" not in text


async def test_weekly_plan_creates_one_task_per_item_due_at_the_end_of_the_week(authed, llm):
    body = await run(authed, llm, "Plan my week", step("s1", "PLANNER", "CREATE_PLAN", title="Launch week", period="week",
                                                       start_date=day(1), items="Draft post; Review design\nShip it"))
    assert body["execution"]["status"] == "COMPLETED" and "Created plan 'Launch week' with 3 task(s)" in body["response"]
    items = (await authed.get("/api/v1/tasks")).json()["items"]
    assert sorted(t["title"] for t in items) == ["Draft post", "Review design", "Ship it"]
    assert {t["plan"] for t in items} == {"Launch week"} and len({t["due"] for t in items}) == 1


# ---------------------------------------------------------------- reminders through chat
async def test_recurring_reminder_is_honest_about_defaults_and_delivery(authed, llm, db):
    await set_timezone(authed)
    body = await run(authed, llm, "Remind me every Sunday to review my budget",
                     step("s1", "PLANNER", "CREATE_REMINDER", message="Review grocery budget", frequency="weekly", day="Sunday"))
    text = body["response"]
    assert body["execution"]["status"] == "COMPLETED"
    assert "Every Sunday at 09:00 (Asia/Kolkata)" in text
    assert "09:00 was assumed" in text and "Notifications are not active yet" in text  # never implies an alert will fire
    doc = await db.reminders.find_one({})
    local = doc["next_run_at"].astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    assert local.strftime("%A %H:%M") == "Sunday 09:00" and doc["time_defaulted"] is True and doc["status"] == "active"


async def test_one_time_reminder_in_the_past_is_rejected(authed, llm, db):
    body = await run(authed, llm, "Remind me yesterday",
                     step("s1", "PLANNER", "CREATE_REMINDER", message="Too late", remind_at=(utcnow() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")))
    assert body["execution"]["steps"][0]["error_code"] == "tool_validation_failed"
    assert await db.reminders.count_documents({}) == 0


async def test_reminder_input_rules_ask_for_what_is_missing(authed, llm, db):
    once = await run(authed, llm, "Remind me", step("s1", "PLANNER", "CREATE_REMINDER", message="Call mum"))
    assert once["execution"]["error_code"] == "tool_validation_failed" and "remind_at" in once["response"]
    weekly = await run(authed, llm, "Remind me weekly", step("s1", "PLANNER", "CREATE_REMINDER", message="Gym", frequency="weekly"))
    assert "weekday" in weekly["response"]
    assert await db.reminders.count_documents({}) == 0


async def test_update_and_cancel_reminder_by_message(authed, llm, db):
    await run(authed, llm, "r", step("s1", "PLANNER", "CREATE_REMINDER", message="Water the plants", frequency="daily", at_time="07:30"))
    updated = await run(authed, llm, "Move it to evening",
                        step("s1", "PLANNER", "UPDATE_REMINDER", reminder="plants", at_time="19:00"))
    assert "19:00" in updated["response"] and (await db.reminders.find_one({}))["at_time"] == "19:00"
    cancelled = await run(authed, llm, "Cancel it", step("s1", "PLANNER", "CANCEL_REMINDER", reminder="plants"))
    doc = await db.reminders.find_one({})
    assert "Cancelled reminder" in cancelled["response"] and doc["status"] == "cancelled" and doc["next_run_at"] is None
    assert (await authed.get("/api/v1/reminders")).json()["total"] == 0
    assert (await authed.get("/api/v1/reminders?status=cancelled")).json()["total"] == 1


# ---------------------------------------------------------------- REST
async def test_task_rest_lifecycle_and_validation(authed):
    created = (await authed.post("/api/v1/tasks", json={"title": "  Plan   trip ", "priority": "HIGH", "due_date": day(3)})).json()
    assert created["title"] == "Plan trip" and created["priority"] == "high"
    tid = created["id"]
    assert (await authed.patch(f"/api/v1/tasks/{tid}", json={"title": "Plan Goa trip"})).json()["title"] == "Plan Goa trip"
    assert (await authed.patch(f"/api/v1/tasks/{tid}", json={})).status_code == 422  # nothing to update
    assert (await authed.post("/api/v1/tasks", json={"title": "x", "due_date": "next week"})).status_code == 422
    assert (await authed.post(f"/api/v1/tasks/{tid}/complete")).json()["status"] == "done"
    assert (await authed.delete(f"/api/v1/tasks/{tid}")).status_code == 204
    assert (await authed.delete(f"/api/v1/tasks/{tid}")).json()["error"]["code"] == "task_not_found"
    assert (await authed.patch("/api/v1/tasks/not-an-id", json={"title": "x"})).status_code == 422


async def test_reminder_rest_lifecycle(authed):
    created = (await authed.post("/api/v1/reminders", json={"message": "Stretch", "frequency": "daily", "at_time": "10:00"})).json()
    assert created["schedule"].startswith("Every day at 10:00") and "not active yet" in created["notice"]
    rid = created["id"]
    changed = (await authed.patch(f"/api/v1/reminders/{rid}", json={"frequency": "weekly", "day": "friday"})).json()
    assert changed["schedule"].startswith("Every Friday at 10:00")
    assert (await authed.post(f"/api/v1/reminders/{rid}/cancel")).json()["status"] == "cancelled"
    assert (await authed.patch(f"/api/v1/reminders/{rid}", json={"message": "x"})).json()["error"]["code"] == "reminder_not_found"
    assert (await authed.delete(f"/api/v1/reminders/{rid}")).status_code == 204


async def test_planner_data_is_private_to_each_user(authed, make_client):
    tid = (await authed.post("/api/v1/tasks", json={"title": "Alice only"})).json()["id"]
    rid = (await authed.post("/api/v1/reminders", json={"message": "Alice reminder", "frequency": "daily"})).json()["id"]
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    assert (await mallory.get("/api/v1/tasks")).json()["total"] == 0
    assert (await mallory.get("/api/v1/reminders")).json()["total"] == 0
    for method, url, kw in [("patch", f"/api/v1/tasks/{tid}", {"json": {"title": "pwned"}}), ("delete", f"/api/v1/tasks/{tid}", {}),
                            ("post", f"/api/v1/tasks/{tid}/complete", {}), ("post", f"/api/v1/reminders/{rid}/cancel", {}),
                            ("delete", f"/api/v1/reminders/{rid}", {})]:
        r = await getattr(mallory, method)(url, **kw)
        assert r.status_code == 404, (method, url)
    assert (await authed.get("/api/v1/tasks")).json()["items"][0]["title"] == "Alice only"


async def test_agent_cannot_touch_another_users_tasks_by_id(authed, llm, make_client):
    tid = (await authed.post("/api/v1/tasks", json={"title": "Alice secret"})).json()["id"]
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    plan_for(llm, [P], step("s1", "PLANNER", "COMPLETE_TASK", task=tid))
    body = (await chat(mallory, "complete that")).json()
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found"
    assert (await authed.get("/api/v1/tasks?status=done")).json()["total"] == 0


@pytest.mark.parametrize("path", ["/api/v1/tasks", "/api/v1/reminders"])
async def test_planner_endpoints_require_authentication(client, path):
    assert (await client.get(path)).status_code == 401

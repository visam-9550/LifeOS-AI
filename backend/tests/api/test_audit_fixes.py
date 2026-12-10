"""Regression tests for the issues found in the whole-app audit (agents, routing, timezone, clearing fields, OAuth return, paging)."""
from datetime import datetime, timedelta, timezone

from app.schemas.execution import PlanDraft
from app.schemas.intent import Intent
from app.schemas.mail_drafts import StructuredReply, SubjectsDraft
from tests.api.test_assistant import chat
from tests.api.test_calendar import connect_calendar
from tests.api.test_execution import plan_for
from tests.conftest import STRONG_PASSWORD, register
from tests.fakes.fake_llm import make_intent
from tests.fakes.fake_mail import connect_account, make_message
from tests.fakes.fake_tools import step


def day(offset: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset)).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- finance
async def test_a_budget_for_a_category_nothing_can_have_asks_which_one(authed, llm):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_BUDGET", category="food", amount="5000", currency="INR"))
    body = (await chat(authed, "Set a monthly food budget of 5000 rupees")).json()
    assert body["execution_status"] == "clarification_needed"
    q = body["follow_up"]["questions"][0]
    assert q["options"][:2] == ["groceries", "dining"] and "no 'food' category" in body["response"]
    assert (await authed.get("/api/v1/finance/budgets")).json()["items"] == []
    ok = await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "5000", "currency": "INR"})
    assert ok.status_code == 201


async def test_a_custom_category_the_user_already_spends_in_is_accepted(authed):
    await authed.post("/api/v1/finance/transactions", json={"amount": "300", "currency": "INR", "category": "pets", "description": "dog food"})
    r = await authed.post("/api/v1/finance/budgets", json={"category": "pets", "amount": "2000", "currency": "INR"})
    assert r.status_code == 201, r.text


async def test_change_my_groceries_budget_and_loose_period_words(authed, llm):
    await authed.post("/api/v1/finance/budgets", json={"category": "groceries", "amount": "10000", "currency": "INR"})
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "UPDATE_BUDGET", budget="groceries", amount="15000", period="current_month"))
    body = (await chat(authed, "Change my groceries budget to 15000")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    assert (await authed.get("/api/v1/finance/budgets")).json()["items"][0]["budget"]["limit"] == "15000.00"


async def test_a_question_no_action_fits_is_answered_in_conversation(authed, llm):
    llm.classifier = lambda m, h: make_intent([Intent.FINANCE], "advice", action=False)
    llm.plan_draft = PlanDraft(steps=[])
    llm.reply = "Try a weekly grocery budget."
    body = (await chat(authed, "I spend too much on food, how can I save?")).json()
    assert body["execution"] is None and body["response"] == "Try a weekly grocery budget."


async def test_an_action_no_tool_covers_is_still_reported(authed, llm):
    llm.classifier = lambda m, h: make_intent([Intent.PLANNER], "delete everything", action=True)
    llm.plan_draft = PlanDraft(steps=[])
    body = (await chat(authed, "Delete all my tasks")).json()
    assert "can't perform that operation" in body["response"]


async def test_a_missing_detail_before_anything_ran_is_a_question_not_a_failure(authed, llm):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="450", currency="INR"))
    body = (await chat(authed, "I spent 450")).json()
    assert body["execution_status"] == "clarification_needed"


async def test_clearing_a_transaction_description(authed):
    tx = (await authed.post("/api/v1/finance/transactions", json={"amount": "99", "currency": "INR", "category": "dining", "description": "Lunch",
                                                                   "notes": "with Sam"})).json()
    r = await authed.patch(f"/api/v1/finance/transactions/{tx['id']}", json={"description": "", "notes": ""})
    assert r.status_code == 200, r.text
    assert r.json()["description"] is None and not r.json()["notes"]


async def test_transactions_can_be_paged_past_fifty(authed):
    assert (await authed.get("/api/v1/finance/transactions", params={"limit": 75})).status_code == 200


# ---------------------------------------------------------------- calendar
async def test_moving_an_event_to_a_new_time_keeps_its_day(authed, fake_mail, fake_calendar, llm):
    await connect_calendar(authed, fake_mail)
    d = day(3)
    fake_calendar.add("me@example.com", "sp1", "Sync with Priya", f"{d}T15:00:00", f"{d}T16:00:00", tz="UTC")
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "UPDATE_EVENT", event="sync with Priya", new_time="17:00"))
    body = (await chat(authed, "Push my sync with Priya to 5pm")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    raw = fake_calendar.store[("me@example.com", "sp1")]
    assert raw["start"]["dateTime"].startswith(f"{d}T17:00") and raw["end"]["dateTime"].startswith(f"{d}T18:00")


async def test_a_failed_calendar_sign_in_goes_back_to_the_calendar(authed, fake_mail):
    url = (await authed.get("/api/v1/calendar/oauth/authorize", params={"access": "read_write"})).json()["authorization_url"]
    from tests.fakes.fake_mail import state_from
    r = await authed.get("/api/v1/email/oauth/gmail/callback", params={"error": "access_denied", "state": state_from(url)}, follow_redirects=False)
    assert r.status_code == 302 and "/calendar?error=access_denied" in r.headers["location"]


# ---------------------------------------------------------------- email
async def test_a_draft_to_a_name_uses_their_address_from_the_mailbox_and_gets_a_subject(authed, fake_mail, llm):
    await connect_account(authed, fake_mail)
    fake_mail.add(make_message("r1", "R1", "Offsite", "raj@acme.com", "Ideas by Friday please", days_ago=2))
    llm.generated[StructuredReply] = StructuredReply(greeting="Hi Raj,", paragraphs=["Here is the agenda for Friday."], sign_off="Thanks")
    llm.generated[SubjectsDraft] = SubjectsDraft(subjects=["Agenda for Friday's meeting", "Friday agenda"])
    plan_for(llm, [Intent.EMAIL], step("s1", "EMAIL", "DRAFT_EMAIL", instruction="send the agenda", to="Raj"))
    body = (await chat(authed, "Email Raj the agenda")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    assert "raj@acme.com" in body["response"] and "Subject: Agenda for Friday's meeting" in body["response"]


async def test_a_draft_to_an_unknown_name_asks_for_the_address(authed, fake_mail, llm):
    await connect_account(authed, fake_mail)
    plan_for(llm, [Intent.EMAIL], step("s1", "EMAIL", "DRAFT_EMAIL", instruction="hello", to="Zara"))
    body = (await chat(authed, "Email Zara hello")).json()
    assert "I don't have an email address for Zara" in body["response"]


# ---------------------------------------------------------------- learning
async def test_quiz_me_is_offered_for_one_click_confirmation_not_refused(authed, llm):
    plan_for(llm, [Intent.LEARNING], step("s1", "LEARNING", "CREATE_LEARNING_GOAL", topic="Python"))
    await chat(authed, "I want to learn Python")
    plan_for(llm, [Intent.LEARNING], step("s1", "LEARNING", "CREATE_QUIZ", goal="Python", count="3"), action=False)
    body = (await chat(authed, "Quiz me on it")).json()
    assert body["execution"]["status"] == "AWAITING_CONFIRMATION", body
    assert "you only mentioned it" not in body["response"]


# ---------------------------------------------------------------- planner fields
async def test_task_notes_estimate_and_list_can_be_cleared_but_chat_never_clears_by_omission(authed, llm):
    t = (await authed.post("/api/v1/tasks", json={"title": "Report", "description": "draft", "estimate_minutes": 60, "list_name": "Work"})).json()
    plan_for(llm, [Intent.PLANNER], step("s1", "PLANNER", "UPDATE_TASK", task="Report", title="Quarterly report"))
    await chat(authed, "Rename the report task to Quarterly report")
    kept = (await authed.get("/api/v1/tasks", params={"q": "quarterly"})).json()["items"][0]
    assert (kept["description"], kept["estimate_minutes"], kept["list_name"]) == ("draft", 60, "Work")
    cleared = (await authed.patch(f"/api/v1/tasks/{t['id']}", json={"description": None, "estimate_minutes": None, "list_name": None})).json()
    assert (cleared["description"], cleared["estimate_minutes"], cleared["list_name"]) == (None, None, None)
    assert (await authed.patch(f"/api/v1/tasks/{t['id']}", json={})).status_code == 422


# ---------------------------------------------------------------- timezone
async def test_registration_keeps_the_browsers_timezone_and_ignores_a_bad_one(client, make_client):
    r = await client.post("/api/v1/auth/register", json={"full_name": "Asha Rao", "email": "asha@example.com", "password": STRONG_PASSWORD,
                                                         "confirm_password": STRONG_PASSWORD, "timezone": "Asia/Kolkata"})
    assert r.status_code == 201 and r.json()["user"]["preferences"]["timezone"] == "Asia/Kolkata"
    other = await make_client()
    r2 = await other.post("/api/v1/auth/register", json={"full_name": "Bo Lee", "email": "bo@example.com", "password": STRONG_PASSWORD,
                                                         "confirm_password": STRONG_PASSWORD, "timezone": "Mars/Olympus"})
    assert r2.status_code == 201 and r2.json()["user"]["preferences"]["timezone"] == "UTC"
    _ = register


def test_an_email_address_in_a_new_events_title_becomes_a_guest():
    from app.tools.calendar import CreateEventToolIn
    i = CreateEventToolIn.model_validate({"title": "Call with bob@example.com", "start": "2030-01-09T11:00"})
    assert (i.title, i.attendees) == ("Call with Bob", ["bob@example.com"])
    kept = CreateEventToolIn.model_validate({"title": "Sync", "start": "2030-01-09T11:00", "attendees": "amy@example.com"})
    assert (kept.title, kept.attendees) == ("Sync", ["amy@example.com"])

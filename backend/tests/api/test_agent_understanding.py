"""Agent understanding fixes found with real-model scenario runs: weekdays, currencies, statements of spending, repeating events, duplicates and
"which one?" answers. The model is scripted here; what is tested is everything the backend decides around it."""
from datetime import datetime, timezone

from app.services.calendar_service import rrule
from app.services.refs import choose_one, split_choice
from app.utils.when import date_table, default_currency, local_now_text, stated_currencies
from tests.api.test_assistant import chat
from tests.api.test_calendar import connect_calendar
from tests.api.test_execution import plan_for
from tests.api.test_planner import set_timezone
from tests.fakes.fake_calendar import tomorrow
from tests.fakes.fake_tools import step
from app.schemas.intent import Intent

NOW = datetime(2026, 11, 29, 5, 0, tzinfo=timezone.utc)  # Sunday 10:30 in Kolkata


# ---------------------------------------------------------------- dates and currencies the model is given
def test_the_model_gets_a_date_table_instead_of_computing_weekdays():
    table = date_table("Asia/Kolkata", NOW)
    assert table.splitlines()[0] == "Sun 2026-11-29 (today)" and "Fri 2026-12-04" in table and "Mon 2026-12-07" in table
    assert "next week = 2026-11-30 to 2026-12-06" in table and "last month = October 2026 (2026-10-01 to 2026-10-31)" in table
    assert local_now_text("Asia/Kolkata", NOW) == "Sunday 2026-11-29 10:30 (Asia/Kolkata)"


def test_currencies_are_only_what_the_user_said_or_their_default():
    assert stated_currencies("I paid 499 for Netflix") == set()
    assert stated_currencies("spent Rs 250") == stated_currencies("250 rupees") == stated_currencies("₹250") == {"INR"}
    assert stated_currencies("Spent $20 on a book") == {"USD"} and stated_currencies("salary 50000 INR") == {"INR"}
    assert default_currency("Asia/Kolkata") == "INR" and default_currency("America/New_York") == "USD" and default_currency("UTC") is None


async def test_a_guessed_currency_is_replaced_by_the_users_default(authed, llm, db):
    await set_timezone(authed, "Asia/Kolkata")
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="499", currency="USD", description="Netflix"))
    body = (await chat(authed, "I paid 499 for Netflix")).json()
    assert body["execution_status"] == "executed" and "INR 499.00" in body["response"]
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="20", currency="USD", category="shopping", description="book"))
    stated = (await chat(authed, "Spent $20 on a book")).json()
    assert "USD 20.00" in stated["response"]  # a currency the user stated is kept


async def test_a_change_the_user_only_mentioned_waits_for_one_click_confirmation(authed, llm, db):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="250", currency="INR", category="dining", description="lunch"), action=False)
    body = (await chat(authed, "lunch was 250 today")).json()
    ex = body["execution"]
    assert body["execution_status"] == "awaiting_confirmation" and await db.financial_transactions.count_documents({}) == 0
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.json()["status"] == "COMPLETED" and await db.financial_transactions.count_documents({}) == 1


# ---------------------------------------------------------------- duplicates and "which one?"
class Item:
    def __init__(self, title, detail):
        self.title, self.detail = title, detail


def test_identical_duplicates_are_not_a_choice_but_different_items_are():
    a, b = Item("buy groceries", "no due date"), Item("buy groceries", "no due date")
    assert choose_one([a, b], "buy groceries", "task", lambda t: t.title, lambda t: t.detail) is a
    c = Item("buy groceries", "due Mon 30 Nov")
    try:
        choose_one([a, c], "buy groceries", "task", lambda t: t.title, lambda t: t.detail)
        raise AssertionError("expected a question")
    except Exception as exc:  # noqa: BLE001
        assert exc.code == "ambiguous_reference" and [d["option"] for d in exc.details] == ["buy groceries (no due date)", "buy groceries (due Mon 30 Nov)"]
    assert split_choice("buy groceries (due Mon 30 Nov)") == ("buy groceries", "due Mon 30 Nov") and split_choice("pay rent") == ("pay rent", None)


async def test_a_which_one_question_offers_the_choices_and_a_picked_choice_resolves(authed, llm, db):
    for due in (None, "2099-12-04"):
        plan_for(llm, [Intent.PLANNER], step("s1", "PLANNER", "CREATE_TASK", title="file taxes", **({"due_date": due} if due else {})))
        await chat(authed, "Add a task to file taxes")
    plan_for(llm, [Intent.PLANNER], step("s1", "PLANNER", "COMPLETE_TASK", task="file taxes"))
    asked = (await chat(authed, "Mark file taxes as done")).json()
    assert asked["execution_status"] == "clarification_needed"  # a question, not "couldn't complete"
    options = asked["follow_up"]["questions"][0]["options"]
    assert sorted(options) == ["file taxes (due Fri 04 Dec)", "file taxes (no due date)"] and asked["response"].startswith("I found more than one match")
    plan_for(llm, [Intent.PLANNER], step("s1", "PLANNER", "COMPLETE_TASK", task="file taxes (due Fri 04 Dec)"))
    done = (await chat(authed, "file taxes (due Fri 04 Dec)", asked["conversation_id"])).json()
    assert done["execution_status"] == "executed"
    left = await db.tasks.find_one({"status": "open"})
    assert left["title"] == "file taxes" and left.get("due_at") is None  # the one WITH the due date was completed


async def test_a_picked_event_choice_resolves_to_that_event(authed, fake_mail, fake_calendar, llm):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "a", "Sync", f"{tomorrow()}T10:00:00", f"{tomorrow()}T11:00:00")
    fake_calendar.add("me@example.com", "b", "Sync", f"{tomorrow(2)}T10:00:00", f"{tomorrow(2)}T11:00:00")
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "UPDATE_EVENT", event="Sync", start=f"{tomorrow(2)}T14:00"))
    asked = (await chat(authed, "Move Sync to 2pm")).json()
    second = asked["follow_up"]["questions"][0]["options"][1]
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "UPDATE_EVENT", event=second, start=f"{tomorrow(2)}T14:00"))
    done = (await chat(authed, second, asked["conversation_id"])).json()
    assert done["execution_status"] == "executed" and fake_calendar.store[("me@example.com", "b")]["start"]["dateTime"].startswith(f"{tomorrow(2)}T14:00")
    assert fake_calendar.store[("me@example.com", "a")]["start"]["dateTime"].startswith(f"{tomorrow()}T10:00")


# ---------------------------------------------------------------- repeating events
def test_repeat_rules():
    assert rrule("none", None, None) is None and rrule("weekly", None, None) == ["RRULE:FREQ=WEEKLY"]
    assert rrule("weekdays", "2026-12-31", None) == ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20261231T235959Z"]
    assert rrule("daily", "2026-12-31", 10) == ["RRULE:FREQ=DAILY;COUNT=10"]


async def test_a_repeating_meeting_is_one_calendar_event_with_a_rule(authed, fake_mail, fake_calendar, llm):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "CREATE_EVENT", title="Team sync", start="2099-03-09T10:00", repeat="Weekly"))
    body = (await chat(authed, "Schedule a team sync every Monday at 10am")).json()
    assert body["execution_status"] == "executed" and "It repeats." in body["response"]
    assert fake_calendar.last_body["recurrence"] == ["RRULE:FREQ=WEEKLY"]
    r = await authed.post("/api/v1/calendar/events", json={"title": "Standup", "start": "2099-03-09T09:30", "repeat": "weekdays", "repeat_count": 20})
    assert r.status_code == 201 and fake_calendar.last_body["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=20"]


async def test_an_unclear_category_is_a_question_with_the_categories_as_answers(authed, llm):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_EXPENSE", amount="20", currency="INR", description="book"))
    body = (await chat(authed, "Spent 20 on a book")).json()
    q = body["follow_up"]["questions"][0]
    assert body["execution_status"] == "clarification_needed" and q["question"] == "Which category fits?" and "Shopping" in q["options"]
    assert body["response"].startswith("I am not sure which category fits 'book'")


async def test_a_transaction_without_a_description_uses_the_users_own_words(authed, llm, db):
    plan_for(llm, [Intent.FINANCE], step("s1", "FINANCE", "CREATE_INCOME", amount="50000", currency="INR"))  # the model left out what it was for
    body = (await chat(authed, "Record my salary income of 50000 INR")).json()
    assert body["execution_status"] == "executed" and "salary" in body["response"].lower()
    assert (await db.financial_transactions.find_one({}))["description"] == "salary"

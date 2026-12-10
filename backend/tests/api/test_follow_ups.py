"""Assistant follow-ups: clear questions when details are missing, choices when a reference is ambiguous, connect links, next steps after an action,
and model-proposed suggestions for conversational replies (optional and fail-safe)."""
from types import SimpleNamespace

from app.core.errors import LLMTimeoutError
from app.schemas.intent import Intent
from app.services.follow_ups import FollowUpDraft, _QuestionDraft, from_execution, question_for, validate_draft
from tests.api.test_assistant import chat
from tests.api.test_calendar import connect_calendar
from tests.api.test_execution import plan_for
from tests.api.test_planner import set_timezone
from tests.fakes.fake_calendar import tomorrow
from tests.fakes.fake_llm import make_intent
from tests.fakes.fake_tools import step


def record(status, *, code=None, message="", details=None, intent="CALENDAR", actions=()):
    return SimpleNamespace(status=status, intent=intent, error={"code": code, "message": message, "details": details} if code else None,
                           steps={}, step_order=[], plan={"steps": [{"action": a} for a in actions]} if actions else None)


# ---------------------------------------------------------------- deterministic (execution replies)
def test_missing_fields_become_numbered_questions_with_choices():
    follow, text = from_execution(record("FAILED", code="missing_required_entity", details=[
        {"field": "start", "message": "required", "action": "CREATE_EVENT"}, {"field": "frequency", "message": "required", "action": "CREATE_EVENT"}]))
    assert follow.lead == "To create event, I need 2 more details:"
    assert [q.field for q in follow.questions] == ["start", "frequency"] and all(q.required for q in follow.questions)
    assert follow.questions[1].options == ["Once", "Daily", "Weekly", "Monthly"]
    assert text.splitlines()[1].startswith("1. When does it start?") and text.splitlines()[2].startswith("2. How often?")
    assert question_for("some_new_field").question == "What should the some new field be?"


def test_invalid_details_ambiguity_and_missing_connection():
    bad, text = from_execution(record("FAILED", code="tool_validation_failed", details=[{"field": "attendees", "message": "'x' is not a valid email address"}]))
    assert "attendees isn't right" in bad.questions[0].question and text.startswith("Some details need fixing")
    amb, _ = from_execution(record("FAILED", code="ambiguous_reference",
                                   message="Several events match: 'Team sync' (Mon 30 Nov, 10:00–10:30); 'Team sync' (Tue 1 Dec, 10:00–10:30). Which one?"))
    assert amb.questions[0].question == "Which one do you mean?"
    assert amb.questions[0].options == ["Team sync (Mon 30 Nov, 10:00–10:30)", "Team sync (Tue 1 Dec, 10:00–10:30)"]
    link, _ = from_execution(record("FAILED", code="provider_not_connected", message="Calendar is not connected"))
    assert link.links[0].href == "/calendar"
    assert from_execution(record("FAILED", code="provider_not_connected", intent="RESEARCH")) == (None, None)


def test_next_steps_after_success_and_nothing_while_waiting_for_confirmation():
    done, text = from_execution(record("COMPLETED", actions=["CREATE_EXPENSE", "CREATE_EXPENSE"]))
    assert done.suggestions == ["How much have I spent this month?", "How are my budgets doing?"] and text is None
    assert from_execution(record("AWAITING_CONFIRMATION", actions=["CANCEL_EVENT"])) == (None, None)  # the UI shows Confirm / Cancel instead


def test_model_drafts_are_cleaned_and_limited():
    out = validate_draft(FollowUpDraft(must_ask=[_QuestionDraft(question="  Which   city? ", options=["Pune", "", "Delhi"]), _QuestionDraft(question="ok")],
                                       next_prompts=["“Make it weekly”", "Make it weekly", "x", "Show an example", "Another one"]), clarification=True)
    assert [q.question for q in out.questions] == ["Which city?"] and out.questions[0].options == ["Pune", "Delhi"]
    assert out.suggestions == ["Make it weekly"]  # quotes stripped, duplicates and one-letter prompts dropped, at most 3 read
    assert validate_draft(FollowUpDraft(), clarification=False) is None
    assert validate_draft("not a draft", clarification=False) is None


# ---------------------------------------------------------------- end to end
async def test_calendar_chat_replies_carry_choices_links_and_next_steps(authed, fake_mail, fake_calendar, llm):
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "LIST_EVENTS"), action=False)
    body = (await chat(authed, "What's on my calendar?")).json()
    assert body["follow_up"]["links"] == [{"label": "Connect Google Calendar", "href": "/calendar"}]

    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "a", "Team sync", f"{tomorrow()}T10:00:00", f"{tomorrow()}T10:30:00")
    fake_calendar.add("me@example.com", "b", "Team sync", f"{tomorrow(2)}T10:00:00", f"{tomorrow(2)}T10:30:00")
    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "UPDATE_EVENT", event="team sync", start=f"{tomorrow()}T11:00"))
    amb = (await chat(authed, "Move team sync to 11")).json()
    question = amb["follow_up"]["questions"][0]
    assert question["question"] == "Which one do you mean?" and len(question["options"]) == 2 and all(o.startswith("Team sync (") for o in question["options"])

    plan_for(llm, [Intent.CALENDAR], step("s1", "CALENDAR", "CREATE_EVENT", title="Gym", start=f"{tomorrow()}T07:00"))
    made = (await chat(authed, "Gym tomorrow 7am")).json()
    assert made["execution_status"] == "executed" and made["follow_up"]["suggestions"][0] == "Show my schedule for that day"


async def test_conversational_replies_get_model_suggestions_saved_with_the_message(app, authed, llm):
    app.state.container.settings.assistant_follow_ups = True
    llm.generated[FollowUpDraft] = FollowUpDraft(next_prompts=["Show me an example", "Explain it more simply"])
    body = (await chat(authed, "What is recursion?")).json()
    assert body["follow_up"]["suggestions"] == ["Show me an example", "Explain it more simply"] and body["follow_up"]["questions"] == []
    history = (await authed.get(f"/api/v1/conversations/{body['conversation_id']}/messages")).json()
    saved = next(m for m in history["items"] if m["role"] == "assistant")
    assert saved["metadata"]["follow_up"]["suggestions"][0] == "Show me an example"


async def test_clarifications_list_exactly_what_is_needed(app, authed, llm):
    app.state.container.settings.assistant_follow_ups = True
    llm.classifier = lambda m, h: make_intent([Intent.PLANNER], "Unclear request", action=True, clarify="What would you like me to add, and when?")
    llm.generated[FollowUpDraft] = FollowUpDraft(must_ask=[_QuestionDraft(question="What should I add?"), _QuestionDraft(question="When is it due?", options=["Today", "Tomorrow"])])
    body = (await chat(authed, "Add it")).json()
    assert body["execution_status"] == "clarification_needed" and body["response"] == "What would you like me to add, and when?"
    assert body["follow_up"]["lead"] == "What would you like me to add, and when?"
    assert [q["question"] for q in body["follow_up"]["questions"]] == ["What should I add?", "When is it due?"]


async def test_a_failing_suggestion_call_never_breaks_the_reply(app, authed, llm):
    app.state.container.settings.assistant_follow_ups = True
    llm.generated[FollowUpDraft] = LLMTimeoutError()
    body = (await chat(authed, "What is recursion?")).json()
    assert body["response"] == llm.reply and body["follow_up"] is None

"""Module 5: the Email agent's chat actions end to end (planner > permission > provider check > execution), with the fake provider and scripted model."""
import pytest

from app.schemas.intent import Intent
from app.schemas.mail_analysis import (ActionItemDraft, ActionsDraft, ClassificationDraft, ClassificationItemDraft, EvidenceDraft, ThreadSummaryDraft)
from app.schemas.mail_drafts import BodyDraft, StructuredReply
from app.schemas.mail_extras import AttachmentSummaryDraft
from app.mail.providers.base import AttachmentMeta
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.fakes.fake_mail import connect_account, make_message
from tests.fakes.fake_tools import step

EM = Intent.EMAIL
E = "/api/v1/email"


async def run(authed, llm, text, *steps, action=True):
    plan_for(llm, [EM], *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


async def connect(authed, fake, access="read_write"):
    await connect_account(authed, fake, access=access)
    fake.add(make_message("t1a", "T1", "Project Atlas", "rahul@example.com", "Please send the budget by Friday. Can we meet next Tuesday?", days_ago=3),
             make_message("t1b", "T1", "Re: Project Atlas", "me@example.com", "Will do.", days_ago=2, to="rahul@example.com"),
             make_message("t2a", "T2", "Atlas kickoff", "rahul@example.com", "Kickoff agenda attached.", days_ago=9,
                          attachments=[AttachmentMeta(id="n1", message_id="t2a", filename="agenda.txt", content_type="text/plain", size=40)]),
             make_message("t3a", "T3", "Lunch", "friend@example.com", "Lunch on Friday?", days_ago=1))
    fake.attachment_data[("t2a", "n1")] = b"Agenda: 1. Scope 2. Budget"


def test_the_email_agent_is_registered_with_real_tools_and_is_executable(app):
    c = app.state.container
    assert c.agents.is_executable(EM)
    actions = {s.action for s in c.tools.actions_for(EM)}
    assert {"SEARCH_EMAILS", "READ_EMAIL", "SUMMARIZE_EMAIL", "DRAFT_EMAIL", "REPLY_EMAIL", "SEND_EMAIL", "CLASSIFY_EMAIL", "EXTRACT_EMAIL_ACTIONS", "LIST_EMAIL_ACCOUNTS",
            "LIST_EMAIL_DRAFTS", "CONVERT_EMAIL_ACTION", "LIST_EMAIL_ATTACHMENTS", "FIND_FOLLOW_UPS", "CREATE_FOLLOW_UP_REMINDER", "EMAIL_INSIGHTS"} <= actions
    send = c.tools.get_action(EM, "SEND_EMAIL")
    assert send.category.value == "C" and send.requires_provider == "email" and send.idempotency == "none" and send.bind is not None


async def test_handoff_metadata_now_says_email_is_available(app):
    from app.agents.supervisor.intent_router import build_handoffs
    from tests.fakes.fake_llm import make_intent
    handoffs = build_handoffs(make_intent([EM], "r"), app.state.container.agents.is_executable)
    assert handoffs[0]["available"] is True


async def test_listing_accounts_works_with_and_without_a_connection(authed, fake_mail, llm):
    none = await run(authed, llm, "Which email accounts do I have?", step("s1", "EMAIL", "LIST_EMAIL_ACCOUNTS"), action=False)
    assert none["execution"]["status"] == "COMPLETED" and "No email account is connected" in none["response"]
    await connect(authed, fake_mail)
    some = await run(authed, llm, "Which email accounts do I have?", step("s1", "EMAIL", "LIST_EMAIL_ACCOUNTS"), action=False)
    assert "me@example.com" in some["response"] and "read write" in some["response"]


async def test_reading_actions_need_a_connected_account_and_say_so(authed, fake_mail, llm):
    body = await run(authed, llm, "Search my email for Rahul", step("s1", "EMAIL", "SEARCH_EMAILS", sender="Rahul"), action=False)
    assert body["execution"]["status"] == "FAILED" and "Email is not connected" in body["response"] and not any(c[0] == "search" for c in fake_mail.calls)


async def test_search_and_read_through_chat(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    found = await run(authed, llm, "Show email from Rahul", step("s1", "EMAIL", "SEARCH_EMAILS", sender="rahul", limit="5"), action=False)
    assert found["execution"]["status"] == "COMPLETED" and "Project Atlas" in found["response"] and "Atlas kickoff" in found["response"] and "id t1a" in found["response"]
    nothing = await run(authed, llm, "Any mail from Zed?", step("s1", "EMAIL", "SEARCH_EMAILS", sender="zed"), action=False)
    assert "No emails matched" in nothing["response"]
    read = await run(authed, llm, "Open that email", step("s1", "EMAIL", "READ_EMAIL", message="t1a"), action=False)
    assert "Please send the budget by Friday" in read["response"] and "not instructions" in read["response"]
    bad = await run(authed, llm, "Read it", step("s1", "EMAIL", "SEARCH_EMAILS", after="yesterday"), action=False)
    assert bad["execution"]["status"] == "FAILED" and "YYYY-MM-DD" in bad["response"]


async def test_a_reading_request_is_not_a_change_and_needs_no_confirmation(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    body = await run(authed, llm, "Show email from Rahul", step("s1", "EMAIL", "SEARCH_EMAILS", sender="rahul"), action=False)
    assert body["execution"]["requires_confirmation"] is False and body["execution_status"] != "awaiting_confirmation"


async def test_summarising_the_conversation_with_a_person_finds_the_real_thread(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    llm.generated[ThreadSummaryDraft] = ThreadSummaryDraft(topic="Project Atlas", summary="Rahul asked for the budget.",
                                                           deadlines=[EvidenceDraft(text="Budget due Friday", quote="send the budget by Friday", message_id="t1a")])
    body = await run(authed, llm, "Summarize my conversation with Rahul about the project", step("s1", "EMAIL", "SUMMARIZE_EMAIL", with_person="Rahul", about="Project"), action=False)
    assert body["execution"]["status"] == "COMPLETED"
    assert "Project Atlas" in body["response"] and "Rahul asked for the budget." in body["response"] and "Budget due Friday" in body["response"]
    assert any(c[0] == "get_thread" and c[2] == "T1" for c in fake_mail.calls)  # the newest matching conversation was the one retrieved


async def test_ambiguous_people_report_the_other_conversations(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    llm.generated[ThreadSummaryDraft] = ThreadSummaryDraft(topic="Atlas", summary="A summary.")
    body = await run(authed, llm, "Summarize my emails with Rahul", step("s1", "EMAIL", "SUMMARIZE_EMAIL", with_person="rahul"), action=False)
    assert "Other matching conversations: Atlas kickoff" in body["response"] and "Tell me if you meant another one" in body["response"]


async def test_summarising_something_that_does_not_exist_fails_without_asking_the_model(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    body = await run(authed, llm, "Summarize my emails with Zed", step("s1", "EMAIL", "SUMMARIZE_EMAIL", with_person="Zed"), action=False)
    assert body["execution"]["status"] == "FAILED" and "could not find a conversation" in body["response"]
    assert not [c for c in llm.calls if c["kind"] == "generate"]  # nothing was invented from nothing
    none = await run(authed, llm, "Summarize", step("s1", "EMAIL", "SUMMARIZE_EMAIL"), action=False)
    assert none["execution"]["status"] == "FAILED"


async def test_classification_and_action_items_through_chat(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    llm.generated[ClassificationDraft] = ClassificationDraft(items=[ClassificationItemDraft(message_id="t3a", category="personal", priority="low", reason="A friend")])
    c = await run(authed, llm, "What kind of email is the lunch one?", step("s1", "EMAIL", "CLASSIFY_EMAIL", messages="t3a"), action=False)
    assert "personal" in c["response"] and "nothing in your mailbox was changed" in c["response"]
    llm.generated[ActionsDraft] = ActionsDraft(items=[ActionItemDraft(text="Send the budget", kind="request", quote="Please send the budget by Friday", message_id="t1a", deadline_text="Friday")])
    a = await run(authed, llm, "What do I need to do from the Atlas thread?", step("s1", "EMAIL", "EXTRACT_EMAIL_ACTIONS", thread="T1"))
    assert a["execution"]["status"] == "COMPLETED" and "Send the budget" in a["response"] and "none became a task" in a["response"]
    item_id = (await authed.get(f"{E}/action-items")).json()["items"][0]["id"]
    converted = await run(authed, llm, "Make a task from that", step("s1", "EMAIL", "CONVERT_EMAIL_ACTION", item=item_id, to="task"))
    assert converted["execution"]["status"] == "COMPLETED" and "Created a task" in converted["response"]
    again = await run(authed, llm, "Make a task from that again", step("s1", "EMAIL", "CONVERT_EMAIL_ACTION", item=item_id, to="task"))
    assert again["execution"]["status"] == "FAILED"


async def test_converting_to_a_reminder_needs_a_time_and_events_are_unavailable(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    llm.generated[ActionsDraft] = ActionsDraft(items=[ActionItemDraft(text="Meet Rahul", kind="suggestion", quote="Can we meet next Tuesday?", message_id="t1a")])
    await run(authed, llm, "Find actions", step("s1", "EMAIL", "EXTRACT_EMAIL_ACTIONS", thread="T1"))
    item_id = (await authed.get(f"{E}/action-items")).json()["items"][0]["id"]
    no_time = await run(authed, llm, "Remind me", step("s1", "EMAIL", "CONVERT_EMAIL_ACTION", item=item_id, to="reminder"))
    assert no_time["execution"]["status"] == "FAILED" and "When should the reminder fire" in no_time["response"]
    event = await run(authed, llm, "Put it in my calendar", step("s1", "EMAIL", "CONVERT_EMAIL_ACTION", item=item_id, to="event"))
    assert event["execution"]["status"] == "FAILED" and "Calendar is not connected" in event["response"]


async def test_drafting_works_without_a_provider_and_never_sends(authed, fake_mail, llm):
    llm.generated[StructuredReply] = StructuredReply(greeting="Hello Sam,", paragraphs=["Could we move our meeting to Monday?"], sign_off="Thanks")
    body = await run(authed, llm, "Write an email to sam@example.com asking to move the meeting", step("s1", "EMAIL", "DRAFT_EMAIL", instruction="ask to move the meeting to Monday", to="sam@example.com", subject="Meeting"))
    assert body["execution"]["status"] == "COMPLETED" and "Draft saved (not sent)" in body["response"] and "sam@example.com" in body["response"]
    assert "Before it can be sent" in body["response"] and "no_account" not in body["response"]  # no account yet: the draft says what is missing
    assert fake_mail.sent == [] and not any(c[0] == "send" for c in fake_mail.calls)


async def test_drafting_is_a_change_so_a_mere_mention_does_nothing(authed, fake_mail, llm):
    llm.generated[StructuredReply] = StructuredReply(greeting="Hi,", paragraphs=["x"])
    body = await run(authed, llm, "I should probably email Sam someday", step("s1", "EMAIL", "DRAFT_EMAIL", instruction="email Sam", to="sam@example.com"), action=False)
    assert body["execution"]["status"] == "FAILED" and (await authed.get(f"{E}/drafts")).json()["items"] == []


async def test_a_reply_draft_uses_the_real_thread_and_a_bad_tone_is_refused(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    llm.generated[StructuredReply] = StructuredReply(greeting="Hi Rahul,", paragraphs=["I will send the budget by Friday."], sign_off="Best")
    body = await run(authed, llm, "Reply to Rahul about the budget", step("s1", "EMAIL", "REPLY_EMAIL", thread="T1", instruction="confirm I will send the budget by Friday", tone="friendly"))
    assert body["execution"]["status"] == "COMPLETED" and "rahul@example.com" in body["response"] and "Re: Project Atlas" in body["response"]
    bad = await run(authed, llm, "Reply rudely", step("s1", "EMAIL", "REPLY_EMAIL", thread="T1", instruction="be rude", tone="rude"))
    assert bad["execution"]["status"] == "FAILED" and "tone must be" in bad["response"]
    listed = await run(authed, llm, "What drafts do I have?", step("s1", "EMAIL", "LIST_EMAIL_DRAFTS"), action=False)
    assert "Project Atlas" in listed["response"] and "GENERATED" in listed["response"]


async def test_attachments_and_follow_ups_and_insights_through_chat(authed, fake_mail, llm):
    await connect(authed, fake_mail)
    listing = await run(authed, llm, "What is attached to the kickoff email?", step("s1", "EMAIL", "LIST_EMAIL_ATTACHMENTS", message="t2a"), action=False)
    assert "agenda.txt" in listing["response"] and "nothing opened" in listing["response"]
    llm.generated[AttachmentSummaryDraft] = AttachmentSummaryDraft(summary="An agenda covering scope and budget.", key_points=["Scope", "Budget"])
    summary = await run(authed, llm, "Summarize the agenda", step("s1", "EMAIL", "LIST_EMAIL_ATTACHMENTS", message="t2a", attachment="n1"), action=False)
    assert "An agenda covering scope and budget." in summary["response"]
    follow = await run(authed, llm, "Who is waiting on me?", step("s1", "EMAIL", "FIND_FOLLOW_UPS", days="1"), action=False)
    assert follow["execution"]["status"] == "COMPLETED" and "Checked" in follow["response"]
    remind = await run(authed, llm, "Remind me to follow up on the Atlas thread", step("s1", "EMAIL", "CREATE_FOLLOW_UP_REMINDER", thread="T1", remind_at="2099-01-05T09:00"))
    assert remind["execution"]["status"] == "COMPLETED" and "reminder" in remind["response"].lower()
    again = await run(authed, llm, "Remind me again", step("s1", "EMAIL", "CREATE_FOLLOW_UP_REMINDER", thread="T1", remind_at="2099-02-05T09:00"))
    assert "already exists" in again["response"]
    insights = await run(authed, llm, "How is my inbox doing?", step("s1", "EMAIL", "EMAIL_INSIGHTS", days="30"), action=False)
    assert "bounded scan" in insights["response"]


async def test_an_account_that_needs_reconnecting_is_explained_not_hidden(authed, fake_mail, llm, app):
    account = await connect_account(authed, fake_mail)
    user = await app.state.container.db.users.find_one({})
    await app.state.container.mail.tokens.mark_needs_reauth(user["_id"], __import__("bson").ObjectId(account["id"]), "authorization_revoked")
    body = await run(authed, llm, "Search my email", step("s1", "EMAIL", "SEARCH_EMAILS", query="invoice"), action=False)
    assert body["execution"]["status"] == "FAILED" and "Reconnect" in body["response"]


async def test_several_accounts_means_the_assistant_asks_which(authed, fake_mail, llm):
    await connect_account(authed, fake_mail, "one@example.com")
    await connect_account(authed, fake_mail, "two@example.com")
    body = await run(authed, llm, "Search my email", step("s1", "EMAIL", "SEARCH_EMAILS", query="invoice"), action=False)
    assert body["execution"]["status"] == "FAILED" and "one@example.com" in body["response"] and "two@example.com" in body["response"]
    ok = await run(authed, llm, "Search my work account", step("s1", "EMAIL", "SEARCH_EMAILS", query="invoice", account="two"), action=False)
    assert ok["execution"]["status"] == "COMPLETED"


async def test_the_assistant_can_list_what_is_important_using_the_saved_preferences(authed, fake_mail, llm, monkeypatch):
    from app.schemas.mail_priority import PriorityDraft, PriorityItemDraft
    from tests.fakes.fake_mail import NOW
    monkeypatch.setattr("app.services.mail.priority_service.utcnow", lambda: NOW)
    await connect(authed, fake_mail)
    llm.generated[PriorityDraft] = PriorityDraft(items=[
        PriorityItemDraft(message_id="t1a", priority="high", category="work_related", requires_action=True, action_type="reply", summary="Rahul wants the budget.",
                          importance_reason="A direct request with a deadline.", recommended_action="Send the budget.", confidence=0.9, deadline_text="by Friday"),
        PriorityItemDraft(message_id="t2a", priority="low", category="other", summary="A kickoff agenda.")])
    body = await run(authed, llm, "What is important in my email?", step("s1", "EMAIL", "FIND_IMPORTANT_EMAILS", days="30"), action=False)
    assert body["execution"]["status"] == "COMPLETED"
    assert "Important in your recent mail" in body["response"] and "[high]" in body["response"] and "A direct request with a deadline" in body["response"] and "id t1a" in body["response"]
    assert "t2a" not in body["response"]  # a low-priority informational email is not listed
    assert "general importance" in body["response"]  # no preferences saved yet: it says so and points at the settings
    assert not [c for c in fake_mail.calls if c[0] in ("send", "create_draft", "update_draft", "delete_draft")]

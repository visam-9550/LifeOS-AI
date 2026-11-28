"""Automatic action items (each email checked once) and the counts beside the Email folders and tabs. Fake provider and scripted model: no real mail."""
import pytest

from app.core.errors import LLMProviderError
from app.schemas.mail_analysis import ActionItemDraft, ActionsDraft
from app.schemas.mail_drafts import StructuredReply
from tests.fakes.fake_mail import NOW, connect_account, make_message

E = "/api/v1/email"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    for mod in ("action_service", "priority_service", "followup_service"):
        monkeypatch.setattr(f"app.services.mail.{mod}.utcnow", lambda: NOW)


def item(text, quote, mid):
    return ActionItemDraft(text=text, kind="request", quote=quote, message_id=mid, direction="mine")


def model_calls(llm):
    return [c for c in llm.calls if c["kind"] == "generate"]


async def mailbox(authed, fake):
    await connect_account(authed, fake)
    fake.add(make_message("a1", "TA", "Budget", "rahul@example.com", "Please send the revised budget by Friday.", days_ago=1),
             make_message("b1", "TB", "Contract", "priya@example.com", "Can you sign the contract today?", days_ago=2),
             make_message("c1", "TC", "Lunch", "sam@example.com", "Lunch on Friday?", days_ago=3))
    promo = make_message("p1", "TP", "50% off courses", "deals@shop.example", "Register now and save!", days_ago=1, unsubscribe=True)
    promo.labels = ["CATEGORY_PROMOTIONS"]
    fake.add(promo)


def script(llm):
    llm.generated[ActionsDraft] = lambda messages: ActionsDraft(items=[
        x for x in (item("Send the revised budget", "Please send the revised budget by Friday.", "a1"), item("Sign the contract", "Can you sign the contract today?", "b1"))
        if f'id="{x.message_id}"' in str(messages[1].content)])


async def settle(app):
    """Let the background follow-up count finish."""
    import asyncio
    for task in list(app.state.container.mail.counts._pending.values()):
        try:
            await task
        except Exception:  # noqa: BLE001
            pass
    await asyncio.sleep(0)


async def scan(authed, **body):
    r = await authed.post(f"{E}/action-items/scan", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ================================================================ automatic action items
async def test_a_scan_checks_each_conversation_once_and_skips_adverts_without_asking_the_model(authed, fake_mail, llm):
    await mailbox(authed, fake_mail)
    script(llm)
    first = await scan(authed)
    assert (first["conversations"], first["checked"], first["new"], first["remaining"], first["failed"]) == (4, 3, 2, 0, 0)
    assert first["skipped"] == 1  # the advert in Promotions: marked as checked, the model was never asked about it
    assert len(model_calls(llm)) == 3 and not any('id="p1"' in str(c["messages"][1].content) for c in model_calls(llm))
    texts = {i["text"] for i in (await authed.get(f"{E}/action-items", params={"status": "open"})).json()["items"]}
    assert texts == {"Send the revised budget", "Sign the contract"}

    again = await scan(authed)
    assert (again["checked"], again["skipped"], again["new"]) == (0, 4, 0) and len(model_calls(llm)) == 3  # nothing new: the model is not asked again


async def test_a_new_email_in_a_checked_conversation_is_checked_and_only_that_conversation(authed, fake_mail, llm):
    await mailbox(authed, fake_mail)
    script(llm)
    await scan(authed)
    before = len(model_calls(llm))
    fake_mail.add(make_message("a2", "TA", "Re: Budget", "rahul@example.com", "Also, please share the forecast.", days_ago=0.5))
    out = await scan(authed)
    assert out["checked"] == 1 and len(model_calls(llm)) == before + 1
    assert 'id="a2"' in str(model_calls(llm)[-1]["messages"][1].content)
    # the earlier item is not duplicated by checking the conversation again
    assert [i["text"] for i in (await authed.get(f"{E}/action-items", params={"status": "open"})).json()["items"]].count("Send the revised budget") == 1


async def test_scans_go_a_few_conversations_at_a_time_and_report_what_is_left(authed, fake_mail, llm):
    await mailbox(authed, fake_mail)
    script(llm)
    first = await scan(authed, limit=2)
    assert first["remaining"] == 2 and first["checked"] + first["skipped"] == 2
    second = await scan(authed, limit=2)
    assert second["remaining"] == 0
    assert (await scan(authed, limit=2))["checked"] == 0


async def test_a_conversation_that_fails_is_retried_on_the_next_scan_and_does_not_stop_the_others(authed, fake_mail, llm):
    await mailbox(authed, fake_mail)
    calls = {"n": 0}

    def flaky(messages):
        calls["n"] += 1
        if 'id="b1"' in str(messages[1].content) and calls["n"] < 10:
            raise LLMProviderError()
        return ActionsDraft(items=[])
    llm.generated[ActionsDraft] = flaky
    first = await scan(authed)
    assert first["failed"] == 1 and first["checked"] == 2
    calls["n"] = 100  # the model works again
    second = await scan(authed)
    assert second["checked"] == 1 and second["failed"] == 0  # only the one that failed


async def test_only_one_scan_runs_at_a_time_for_a_user(authed, fake_mail, llm, app):
    await mailbox(authed, fake_mail)
    me = (await authed.get("/api/v1/users/me")).json()["id"]
    app.state.container.mail.actions._running.add(me)
    busy = await scan(authed)
    assert busy["running"] is True and busy["checked"] == 0 and model_calls(llm) == []


async def test_opening_a_conversation_extracts_automatically_but_never_twice_and_check_again_forces_it(authed, fake_mail, llm):
    await mailbox(authed, fake_mail)
    script(llm)
    auto = (await authed.post(f"{E}/extract-actions", json={"thread_id": "TA", "auto": True})).json()
    assert auto["already_checked"] is False and [i["text"] for i in auto["items"]] == ["Send the revised budget"] and len(model_calls(llm)) == 1
    again = (await authed.post(f"{E}/extract-actions", json={"thread_id": "TA", "auto": True})).json()
    assert again["already_checked"] is True and [i["text"] for i in again["items"]] == ["Send the revised budget"] and len(model_calls(llm)) == 1
    assert (await scan(authed))["checked"] == 2  # the scan knows TA was checked when it was opened
    forced = (await authed.post(f"{E}/extract-actions", json={"thread_id": "TA"})).json()
    assert forced["already_checked"] is False and len(model_calls(llm)) == 4


# ================================================================ counts
async def test_counts_for_the_folders_and_tabs(authed, fake_mail, llm, app):
    await mailbox(authed, fake_mail)
    fake_mail.add(make_message("s1", "TS", "Re: Lunch", "me@example.com", "Sure!", days_ago=2.5, to="sam@example.com"),
                  make_message("u1", "TU", "Unread note", "kim@example.com", "Ping", days_ago=1, unread=True, starred=True))
    script(llm)
    await scan(authed)
    llm.generated[StructuredReply] = StructuredReply(greeting="Hi,", paragraphs=["Thanks."], sign_off="Best")
    r1 = await authed.post(f"{E}/drafts/generate", json={"kind": "reply", "thread_id": "TA"})
    r2 = await authed.post(f"{E}/drafts", json={"to": ["x@example.com"], "subject": "Hi", "body": "Hello"})
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text, r2.text)
    c = (await authed.get(f"{E}/counts")).json()
    assert c["mailbox"] == {"all_mail": 6, "inbox": 5, "inbox_unread": 1, "starred": 1, "sent": 1, "drafts": 0}
    assert c["action_items"] == 2 and c["drafts"] == 2 and c["important"] == 0
    assert c["follow_ups"] is None  # being worked out in the background: the other numbers do not wait for it
    await settle(app)
    later = (await authed.get(f"{E}/counts")).json()
    assert isinstance(later["follow_ups"], int) and later["follow_ups"] >= 1  # sam's lunch question is waiting
    assert not [x for x in fake_mail.calls if x[0] in ("send", "create_draft", "update_draft", "delete_draft")]


async def test_a_part_that_fails_is_unknown_not_an_error_and_follow_ups_are_cached(authed, fake_mail, app):
    await mailbox(authed, fake_mail)
    svc = app.state.container.mail.counts
    calls = {"n": 0}
    real = svc._followups.overview

    async def counted(*a, **k):
        calls["n"] += 1
        return await real(*a, **k)
    svc._followups.overview = counted
    await authed.get(f"{E}/counts")
    await settle(app)
    second = (await authed.get(f"{E}/counts")).json()
    await authed.get(f"{E}/counts")
    assert calls["n"] == 1 and second["follow_ups"] is not None  # worked out once, then cached for a few minutes
    await authed.get(f"{E}/counts", params={"refresh": True})
    await settle(app)
    assert calls["n"] == 2

    async def broken(*a, **k):
        raise RuntimeError("provider hiccup")
    svc._followups.overview = broken
    svc._follow_cache.clear()
    await authed.get(f"{E}/counts")
    await settle(app)
    out = (await authed.get(f"{E}/counts")).json()
    assert out["follow_ups"] is None and out["mailbox"]["inbox"] == 4  # unknown, and the rest still arrives


async def test_counts_need_a_connected_account(authed):
    assert (await authed.get(f"{E}/counts")).status_code == 409

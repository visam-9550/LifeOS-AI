"""End-to-end execution tests through the real HTTP API, graph, services and repositories
(fake Mongo or real Mongo via TEST_MONGODB_URL; scripted LLM; TEST-ONLY tools with observable side effects)."""
import asyncio
from datetime import timedelta

import pytest

from app.schemas.execution import PlanDraft
from app.schemas.intent import Intent
from app.utils.time import utcnow
from tests.api.test_assistant import chat, messages_of
from tests.conftest import make_settings, register
from tests.fakes.fake_llm import make_intent
from tests.fakes.fake_tools import step

P, F, E = Intent.PLANNER, Intent.FINANCE, Intent.EMAIL


def plan_for(llm, intents, *steps, action=True):
    llm.classifier = lambda m, h: make_intent(intents, "The user asks for an operation.", action=action)
    llm.plan_draft = PlanDraft(steps=list(steps))


async def get_execution(client, execution_id):
    r = await client.get(f"/api/v1/executions/{execution_id}")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- Module 1 behaviour is preserved without tools
async def test_specialist_without_registered_tools_still_uses_module1_handoff(authed, llm, app):
    app.state.container.tools.clear()  # no tools => no executable agent
    llm.classifier = lambda m, h: make_intent([P], "plan", action=True)
    r = await chat(authed, "Remind me to review my budget.")
    assert r.status_code == 200
    assert r.json()["execution_status"] == "handoff_prepared" and r.json()["execution"] is None
    assert (await authed.get("/api/v1/executions")).json()["total"] == 0


async def test_disabled_agent_is_not_executed_and_falls_back_to_handoff(tools_env, authed, llm, app):
    app.state.container.agents._settings = make_settings(disabled_agents="PLANNER")
    plan_for(llm, [P], step("s1", "PLANNER", "CREATE_TASK", title="Write report"))
    body = (await chat(authed, "Create a task: write report")).json()
    assert body["execution_status"] == "handoff_prepared"
    assert tools_env.calls["create_task"] == 0


# ---------------------------------------------------------------- Category A / B run without confirmation
async def test_category_b_write_executes_and_is_persisted_once(tools_env, authed, llm):
    plan_for(llm, [P], step("s1", "PLANNER", "CREATE_TASK", title="Finish my project", due_date="2026-11-21"))
    r = await chat(authed, "Create a task to finish my project tomorrow.")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["execution_status"] == "executed"
    assert body["execution"]["status"] == "COMPLETED"
    assert body["execution"]["steps"][0]["status"] == "SUCCEEDED"
    assert "Created task 'Finish my project'" in body["response"]
    assert tools_env.calls["create_task"] == 1 and len(tools_env.tasks) == 1
    stored = await get_execution(authed, body["execution"]["id"])  # status comes from the persisted record
    assert stored["status"] == "COMPLETED" and stored["plan_hash"]
    history = await messages_of(authed, body["conversation_id"])
    assert history["items"][-1]["metadata"]["execution"]["status"] == "COMPLETED"


async def test_read_operation_runs_without_writes(tools_env, authed, llm):
    plan_for(llm, [P], step("s1", "PLANNER", "LIST_TASKS"), action=False)  # a read needs no explicit action request
    body = (await chat(authed, "What tasks do I have?")).json()
    assert body["execution_status"] == "executed" and "You have 0 task(s)." in body["response"]
    assert not tools_env.tasks


async def test_replayed_request_does_not_execute_twice(tools_env, authed, llm):
    plan_for(llm, [P], step("s1", "PLANNER", "CREATE_TASK", title="Once only"))
    first = await chat(authed, "Create a task: once only", client_request_id="req-12345678")
    cid = first.json()["conversation_id"]
    second = await chat(authed, "Create a task: once only", cid, client_request_id="req-12345678")
    assert second.json()["message_id"] == first.json()["message_id"]
    assert tools_env.calls["create_task"] == 1


async def test_multi_step_dependencies_run_in_order(tools_env, authed, llm):
    plan_for(llm, [F, P],
             step("a", "FINANCE", "CREATE_BUDGET", category="groceries", amount="5000", currency="INR"),
             step("b", "PLANNER", "CREATE_REMINDER", ["a"], task="Review grocery budget", frequency="weekly", day="Sunday"))
    body = (await chat(authed, "Create a grocery budget of Rs 5000 and remind me every Sunday to review it.")).json()
    assert body["execution"]["status"] == "COMPLETED"
    assert [s["step_id"] for s in body["execution"]["steps"]] == ["step_1", "step_2"]
    assert body["execution"]["steps"][1]["depends_on"] == ["step_1"]
    assert tools_env.order == ["create_budget", "create_reminder"]
    assert str(tools_env.budgets[0]["amount"]) == "5000" and tools_env.budgets[0]["currency"] == "INR"


# ---------------------------------------------------------------- partial failure
async def test_failed_dependency_skips_dependents_but_independent_steps_continue(tools_env, authed, llm):
    plan_for(llm, [P, F],
             step("a", "PLANNER", "CREATE_TASK", title="Independent task"),
             step("b", "FINANCE", "FAIL_WRITE"),
             step("c", "PLANNER", "CREATE_REMINDER", ["b"], task="Depends on b", frequency="daily"))
    body = (await chat(authed, "Do three things.")).json()
    states = {s["step_id"]: s["status"] for s in body["execution"]["steps"]}
    assert states == {"step_1": "SUCCEEDED", "step_2": "FAILED", "step_3": "SKIPPED"}
    assert body["execution"]["status"] == "PARTIALLY_COMPLETED" and body["execution_status"] == "partially_executed"
    assert tools_env.calls["create_reminder"] == 0 and len(tools_env.tasks) == 1  # independent work preserved
    assert "Completed:" in body["response"] and "Could not complete:" in body["response"]
    assert tools_env.calls["fail_write"] == 1  # non-idempotent write: never retried automatically


async def test_all_steps_failing_marks_execution_failed_never_completed(tools_env, authed, llm):
    plan_for(llm, [F], step("a", "FINANCE", "FAIL_WRITE"))
    body = (await chat(authed, "Do the failing thing.")).json()
    assert body["execution"]["status"] == "FAILED" and body["execution_status"] == "execution_failed"
    assert "All done" not in body["response"]


# ---------------------------------------------------------------- tool robustness
async def test_idempotent_read_is_retried_with_backoff_policy(tools_env, authed, llm):
    tools_env.flaky_failures = 2
    plan_for(llm, [F], step("a", "FINANCE", "FLAKY_READ"), action=False)
    body = (await chat(authed, "Check something.")).json()
    assert body["execution"]["status"] == "COMPLETED" and tools_env.calls["flaky_read"] == 3


async def test_tool_timeout_is_reported_as_a_typed_error(tools_env, authed, llm):
    plan_for(llm, [F], step("a", "FINANCE", "SLOW_READ"), action=False)
    body = (await chat(authed, "Check something slow.")).json()
    assert body["execution"]["steps"][0]["error_code"] == "tool_timeout" and body["execution"]["status"] == "FAILED"


async def test_unexpected_tool_exception_never_leaks_details(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CRASH_WRITE"))
    r = await chat(authed, "Crash please.")
    text = r.text
    assert "sk-abcdefgh" not in text and "boom" not in text
    assert r.json()["execution"]["steps"][0]["error_code"] == "execution_failed"


async def test_invalid_tool_output_fails_the_step(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "BAD_OUTPUT"))
    body = (await chat(authed, "Return bad output.")).json()
    assert body["execution"]["status"] == "FAILED"


# ---------------------------------------------------------------- validation of the plan
async def test_missing_required_field_asks_for_it_and_executes_nothing(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK"))  # no title
    body = (await chat(authed, "Create a task.")).json()
    assert body["execution_status"] == "clarification_needed"
    assert body["response"] == "To create task, I need one more detail:\n1. What should it be called?"  # a clear question, not a raw field name
    q = body["follow_up"]["questions"]
    assert body["follow_up"]["lead"] == "To create task, I need one more detail:" and q == [{"question": "What should it be called?", "field": "title", "required": True, "options": []}]
    assert tools_env.calls["create_task"] == 0


@pytest.mark.parametrize("action", ["DROP_DATABASE", "create_task_and_email_everyone"])
async def test_invented_actions_are_rejected(tools_env, authed, llm, action):
    plan_for(llm, [P], step("a", "PLANNER", action, title="x"))
    body = (await chat(authed, "Do something odd.")).json()
    assert body["execution"]["error_code"] == "unsupported_action" and body["execution_status"] == "execution_failed"
    assert not tools_env.calls


async def test_step_for_an_agent_the_user_did_not_request_is_rejected(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "EMAIL", "SEND_EMAIL", to="x@example.com", body="hi"))
    body = (await chat(authed, "Remind me about something.")).json()
    assert body["execution"]["error_code"] == "unsupported_action"
    assert tools_env.calls["send_email"] == 0


async def test_write_without_explicit_request_waits_for_one_click_confirmation(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK", title="Sneaky"), action=False)
    body = (await chat(authed, "I wonder about tasks.")).json()
    ex = body["execution"]
    assert body["execution_status"] == "awaiting_confirmation" and ex["requires_confirmation"] and tools_env.calls["create_task"] == 0
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.status_code == 200 and r.json()["status"] == "COMPLETED" and tools_env.calls["create_task"] == 1


async def test_unknown_fields_from_the_model_are_dropped(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK", title="Real", user_id="someone-else", admin="true"))
    body = (await chat(authed, "Create a task: Real")).json()
    assert body["execution"]["steps"][0]["input"] == {"title": "Real", "due_date": None}


# ---------------------------------------------------------------- confirmation workflow (category C)
async def _awaiting(authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "DELETE_TASK", task_id="task-1"))
    body = (await chat(authed, "Delete task one.")).json()
    assert body["execution_status"] == "awaiting_confirmation", body
    return body


async def test_consequential_operation_waits_for_confirmation_then_runs_once(tools_env, authed, llm):
    body = await _awaiting(authed, llm)
    ex = body["execution"]
    assert ex["status"] == "AWAITING_CONFIRMATION" and ex["confirmation_expires_at"] and ex["steps"][0]["input"] == {"task_id": "task-1"}
    assert "Nothing has been done yet" in body["response"] and tools_env.deleted == []
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.status_code == 200 and r.json()["status"] == "COMPLETED"
    assert tools_env.deleted == ["task-1"]
    again = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert again.status_code == 200 and tools_env.deleted == ["task-1"]  # idempotent: never runs twice
    history = await messages_of(authed, body["conversation_id"])
    assert history["items"][-1]["metadata"]["execution_status"] == "executed"  # outcome visible in the conversation


async def test_plain_follow_up_message_is_not_a_confirmation(tools_env, authed, llm):
    body = await _awaiting(authed, llm)
    llm.classifier = lambda m, h: make_intent([Intent.GENERAL], "chit chat")
    await chat(authed, "yes, go ahead", body["conversation_id"])
    assert tools_env.deleted == []
    assert (await get_execution(authed, body["execution"]["id"]))["status"] == "AWAITING_CONFIRMATION"


async def test_confirmation_with_wrong_plan_hash_is_rejected(tools_env, authed, llm):
    ex = (await _awaiting(authed, llm))["execution"]
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": "0" * 64})
    assert r.status_code == 409 and r.json()["error"]["code"] == "confirmation_required"
    assert tools_env.deleted == []
    ok = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert ok.json()["status"] == "COMPLETED"


async def test_tampered_stored_plan_is_not_run_after_confirmation(tools_env, authed, llm, db):
    ex = (await _awaiting(authed, llm))["execution"]
    await db.executions.update_one({}, {"$set": {"plan.steps": [
        {**(await db.executions.find_one({}))["plan"]["steps"][0], "input": {"task_id": "ALL-TASKS"}}]}})
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.status_code == 409 and tools_env.deleted == []


async def test_expired_confirmation_cannot_be_used(tools_env, authed, llm, db):
    ex = (await _awaiting(authed, llm))["execution"]
    await db.pending_confirmations.update_one({}, {"$set": {"expires_at": utcnow() - timedelta(seconds=1)}})
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.status_code == 410 and r.json()["error"]["code"] == "confirmation_expired"
    assert (await get_execution(authed, ex["id"]))["status"] == "EXPIRED" and tools_env.deleted == []


async def test_cancel_prevents_execution(tools_env, authed, llm):
    ex = (await _awaiting(authed, llm))["execution"]
    r = await authed.post(f"/api/v1/executions/{ex['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    late = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert late.status_code == 409 and late.json()["error"]["code"] == "execution_cancelled"
    assert tools_env.deleted == []


async def test_cannot_cancel_a_finished_execution(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK", title="Done already"))
    ex = (await chat(authed, "Create a task: done already")).json()["execution"]
    r = await authed.post(f"/api/v1/executions/{ex['id']}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_execution_state"


async def test_concurrent_confirmations_run_the_plan_exactly_once(tools_env, authed, llm):
    ex = (await _awaiting(authed, llm))["execution"]
    url, payload = f"/api/v1/executions/{ex['id']}/confirm", {"plan_hash": ex["plan_hash"]}
    results = await asyncio.gather(authed.post(url, json=payload), authed.post(url, json=payload))
    assert all(r.status_code == 200 for r in results)
    assert tools_env.deleted == ["task-1"]


async def test_provider_not_connected_fails_before_asking_for_confirmation(tools_env, authed, llm):
    plan_for(llm, [E], step("a", "EMAIL", "SEND_EMAIL", to="rahul@example.com", body="See you tomorrow"))
    body = (await chat(authed, "Send an email to Rahul.")).json()
    assert body["execution"]["status"] == "FAILED" and body["execution"]["error_code"] == "provider_not_connected"
    assert tools_env.calls["send_email"] == 0 and "not connected" in body["response"]


# ---------------------------------------------------------------- ownership and API hygiene
async def test_other_users_cannot_see_confirm_or_cancel_an_execution(tools_env, authed, llm, make_client):
    ex = (await _awaiting(authed, llm))["execution"]
    mallory = await make_client()
    assert (await register(mallory, "mallory@example.com", "Mallory M")).status_code == 201
    for method, url, kw in [("get", f"/api/v1/executions/{ex['id']}", {}),
                            ("post", f"/api/v1/executions/{ex['id']}/confirm", {"json": {"plan_hash": ex["plan_hash"]}}),
                            ("post", f"/api/v1/executions/{ex['id']}/cancel", {})]:
        r = await getattr(mallory, method)(url, **kw)
        assert r.status_code == 404 and r.json()["error"]["code"] == "execution_not_found", (method, url)
    assert (await mallory.get("/api/v1/executions")).json()["total"] == 0
    assert tools_env.deleted == []


async def test_execution_endpoints_require_auth_and_csrf(tools_env, authed, llm, make_client):
    ex = (await _awaiting(authed, llm))["execution"]
    anon = await make_client()
    assert (await anon.get("/api/v1/executions")).status_code == 401
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]}, csrf=False)
    assert r.status_code == 403 and tools_env.deleted == []


async def test_confirm_validates_payload_and_ids(authed):
    assert (await authed.post("/api/v1/executions/not-an-id/cancel")).status_code == 422
    r = await authed.post("/api/v1/executions/6b0074c122c043b243c884d5/confirm", json={"plan_hash": "short"})
    assert r.status_code == 422


async def test_list_executions_paginates_and_filters(tools_env, authed, llm):
    for n in range(3):
        plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK", title=f"Task {n}"))
        await chat(authed, f"Create task {n}")
    page = (await authed.get("/api/v1/executions?page_size=2")).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["has_more"] is True
    assert (await authed.get("/api/v1/executions?status=FAILED")).json()["total"] == 0


async def test_streaming_emits_execution_event_before_the_final_answer(tools_env, authed, llm):
    plan_for(llm, [P], step("a", "PLANNER", "CREATE_TASK", title="Streamed"))
    r = await authed.post("/api/v1/assistant/chat/stream", json={"content": "Create a task: streamed"})
    assert r.status_code == 200
    events = [line.removeprefix("event: ") for line in r.text.splitlines() if line.startswith("event: ")]
    assert events.index("execution") < events.index("done")


async def test_run_time_authorization_blocks_unconfirmed_consequential_step_even_if_state_is_forced(tools_env, authed, llm, app, db):
    """Defence in depth: someone flips the status to AUTHORIZED without a confirmation record. The step still must not run."""
    ex = (await _awaiting(authed, llm))["execution"]
    await db.executions.update_one({}, {"$set": {"status": "AUTHORIZED"}})
    service = app.state.container.execution_service
    record = await service.run_to_completion((await db.executions.find_one({}))["user_id"], (await db.executions.find_one({}))["_id"])
    assert record.status == "FAILED" and record.steps["step_1"].error_code == "confirmation_required"
    assert tools_env.deleted == [] and ex["status"] == "AWAITING_CONFIRMATION"

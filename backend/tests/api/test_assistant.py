import asyncio
import json

import pytest

from app.core.errors import LLMProviderError, LLMTimeoutError
from tests.conftest import make_settings, register

CHAT = "/api/v1/assistant/chat"


@pytest.fixture
def settings():
    """These are the Module 1 hand-off tests: the specialists that Module 2 made executable are switched off here,
    so they keep verifying the unchanged hand-off path (execution behaviour is covered in test_execution.py)."""
    return make_settings(disabled_agents="PLANNER,FINANCE,LEARNING,MEMORY")


async def chat(client, content, conversation_id=None, **extra):
    payload = {"content": content, **extra}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return await client.post(CHAT, json=payload)


async def messages_of(client, conversation_id):
    r = await client.get(f"/api/v1/conversations/{conversation_id}/messages")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- send / persist / retrieve
async def test_send_message_creates_conversation_and_returns_structured_response(authed, llm):
    r = await chat(authed, "Explain what LangGraph is.")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"conversation_id", "message_id", "response", "primary_intent", "intents", "target_agents",
                         "intent_reason", "confidence", "requires_clarification", "clarification_question",
                         "execution_status", "created_at"}
    assert body["response"] == llm.reply and body["execution_status"] == "completed"
    assert (body["primary_intent"], body["target_agents"]) == ("GENERAL", ["general_assistant"])


async def test_conversation_history_is_saved_and_retrievable(authed):
    first = (await chat(authed, "Explain what LangGraph is.")).json()
    cid = first["conversation_id"]
    second = (await chat(authed, "And what are nodes?", cid)).json()
    assert second["conversation_id"] == cid
    page = await messages_of(authed, cid)
    assert [(m["role"], m["content"]) for m in page["items"]][0] == ("user", "Explain what LangGraph is.")
    assert [m["role"] for m in page["items"]] == ["user", "assistant", "user", "assistant"]
    assistant_msg = page["items"][1]
    assert assistant_msg["intent"] == "GENERAL" and assistant_msg["intent_reason"] and assistant_msg["status"] == "completed"
    conv = (await authed.get(f"/api/v1/conversations/{cid}")).json()
    assert conv["last_message_preview"] and conv["last_message_at"]


async def test_message_pagination_with_cursor(authed):
    cid = (await chat(authed, "msg 0")).json()["conversation_id"]
    for i in range(1, 5):
        await chat(authed, f"msg {i}", cid)  # 10 messages total
    newest = (await authed.get(f"/api/v1/conversations/{cid}/messages?limit=4")).json()
    assert len(newest["items"]) == 4 and newest["has_more"] and newest["items"][-1]["role"] == "assistant"
    older = (await authed.get(f"/api/v1/conversations/{cid}/messages?limit=4&before={newest['next_cursor']}")).json()
    assert [m["content"] for m in older["items"] if m["role"] == "user"] == ["msg 2", "msg 3"] or len(older["items"]) == 4
    oldest = (await authed.get(f"/api/v1/conversations/{cid}/messages?limit=4&before={older['next_cursor']}")).json()
    assert len(oldest["items"]) == 2 and not oldest["has_more"] and oldest["next_cursor"] is None


async def test_empty_and_oversized_messages_rejected(authed):
    assert (await chat(authed, "   ")).status_code == 422
    assert (await chat(authed, "")).status_code == 422
    assert (await chat(authed, "x" * 8001)).status_code == 422


async def test_request_body_size_limit(authed):
    r = await authed.post(CHAT, content=b'{"content": "' + b"a" * 70_000 + b'"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


# ---------------------------------------------------------------- intents (pipeline behaviour with the scripted LLM)
@pytest.mark.parametrize("text,primary,intents,agents,status", [
    ("Explain what LangGraph is.", "GENERAL", ["GENERAL"], ["general_assistant"], "completed"),
    ("Remind me to complete my project tomorrow.", "PLANNER", ["PLANNER"], ["planner_agent"], "handoff_prepared"),
    ("I spent ₹250 on lunch.", "FINANCE", ["FINANCE"], ["finance_agent"], "handoff_prepared"),
    ("How much did I spend on food this month?", "FINANCE", ["FINANCE"], ["finance_agent"], "handoff_prepared"),
    ("I want to learn Python for two hours tomorrow.", "LEARNING", ["LEARNING", "PLANNER"],
     ["learning_agent", "planner_agent"], "handoff_prepared"),
    ("Plan my tomorrow, schedule Python learning and check my monthly expenses.", "PLANNER",
     ["PLANNER", "LEARNING", "FINANCE"], ["planner_agent", "learning_agent", "finance_agent"], "handoff_prepared"),
])
async def test_intent_routing_and_handoff_metadata(authed, text, primary, intents, agents, status):
    body = (await chat(authed, text)).json()
    assert body["primary_intent"] == primary and body["intents"] == intents
    assert body["target_agents"] == agents and body["execution_status"] == status
    assert body["intent_reason"]  # explanation always present
    assert 0 <= body["confidence"] <= 1


async def test_intent_reason_and_entities_are_persisted_and_returned_by_history(authed):
    cid = (await chat(authed, "I spent ₹250 on lunch.")).json()["conversation_id"]
    msg = (await messages_of(authed, cid))["items"][1]
    assert msg["intent"] == "FINANCE" and "expenses" in msg["intent_reason"]
    assert msg["metadata"]["extracted_entities"] == [{"name": "amount", "value": "250"}]
    assert msg["target_agents"] == ["finance_agent"]
    assert "handoff" not in msg["metadata"] and "latency_ms" not in msg["metadata"]  # internal fields are not exposed


async def test_handoff_response_never_claims_execution(authed, llm):
    await chat(authed, "I spent ₹250 on lunch.")
    prompt = llm.streamed_system_prompt()
    assert "Do not claim any action was performed" in prompt and "Finance Agent" in prompt


async def test_clarification_flow_asks_question_and_skips_response_generation(authed, llm):
    body = (await chat(authed, "add that")).json()
    assert body["requires_clarification"] is True and body["execution_status"] == "clarification_needed"
    assert body["response"] == body["clarification_question"] == "What would you like me to add?"
    assert not any(c["kind"] == "stream" for c in llm.calls)  # graph took the clarification branch
    msgs = (await messages_of(authed, body["conversation_id"]))["items"]
    assert msgs[-1]["content"] == "What would you like me to add?"


async def test_missing_clarification_question_is_generated(authed, llm):
    from tests.fakes.fake_llm import make_intent
    from app.schemas.intent import Intent
    llm.classifier = lambda m, h: make_intent([Intent.PLANNER], "Unclear.", confidence=0.2, action=True)  # low confidence, no question
    body = (await chat(authed, "do the thing")).json()
    assert body["requires_clarification"] and body["response"] == "Could you share a few more details?"


# ---------------------------------------------------------------- context awareness
async def test_history_is_sent_to_the_model_so_pronouns_resolve(authed, llm):
    cid = (await chat(authed, "I am learning Python.")).json()["conversation_id"]
    body = (await chat(authed, "Create a learning roadmap for it.", cid)).json()
    assert body["primary_intent"] == "LEARNING"
    sent = "\n".join(str(m.content) for m in llm.last_stream_messages())
    assert "I am learning Python." in sent and llm.reply in sent  # prior user + assistant turns reached the LLM
    structured_prompt = next(c for c in reversed(llm.calls) if c["kind"] == "structured")["messages"][-1].content
    assert "user: I am learning Python." in structured_prompt  # classifier saw the history too
    assert {"name": "topic", "value": "Python"} in body["extracted_entities"]


async def test_context_window_limited_to_20_messages_and_summary_used(authed, llm, app):
    cid = (await chat(authed, "I am learning Python.")).json()["conversation_id"]
    for i in range(12):
        await chat(authed, f"filler {i}", cid)  # 26 messages stored before the next call
    llm.calls.clear()
    await chat(authed, "last question", cid)
    history = [m for m in llm.last_stream_messages()[1:-1]]
    assert len(history) == 20
    assert "I am learning Python." not in "\n".join(str(m.content) for m in history)  # fell out of window...
    assert "Summary: the user is learning Python." in llm.streamed_system_prompt()  # ...but is summarized


# ---------------------------------------------------------------- failures
async def test_llm_provider_failure_preserves_user_message_and_records_failure(authed, llm, db):
    llm.fail_stream = LLMProviderError()
    r = await chat(authed, "Explain what LangGraph is.", client_request_id="req-0001-abcdef")
    assert r.status_code == 502 and r.json()["error"]["code"] == "llm_provider_error"
    assert "Traceback" not in r.text
    convs = (await authed.get("/api/v1/conversations")).json()["items"]
    assert len(convs) == 1
    items = (await messages_of(authed, convs[0]["id"]))["items"]
    assert [m["role"] for m in items] == ["user"] and items[0]["status"] == "failed"  # no assistant reply was saved
    failure = db.execution_failures.docs[0] if hasattr(db.execution_failures, "docs") else await db.execution_failures.find_one({})
    assert failure["error_code"] == "llm_provider_error" and failure["node"] == "generate_response"


async def test_llm_timeout_maps_to_504(authed, llm):
    llm.fail_structured = LLMTimeoutError()
    r = await chat(authed, "hello there")
    assert r.status_code == 504 and r.json()["error"]["code"] == "llm_timeout"


async def test_invalid_structured_output_returns_clean_error(authed, llm, db):
    llm.invalid_structured_calls = 5
    r = await chat(authed, "hello there")
    assert r.status_code == 502 and r.json()["error"]["code"] == "invalid_llm_output"
    failure = db.execution_failures.docs[0] if hasattr(db.execution_failures, "docs") else await db.execution_failures.find_one({})
    assert failure["node"] == "classify_intent"


async def test_unconfigured_llm_gives_clear_configuration_error(settings, db):
    from app.main import create_app
    from tests.conftest import _make_client
    app = create_app(settings, db=db)  # no llm injected, no API key in settings
    async with app.router.lifespan_context(app), await _make_client(app) as c:
        await register(c)
        r = await chat(c, "hello there")
        assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"
        health = (await c.get("/api/v1/assistant/health")).json()
        assert health == {"status": "degraded", "llm_configured": False, "llm_provider": "openai"}


async def test_unexpected_workflow_exception_is_hidden_from_client(authed, llm, db):
    async def boom(*a, **k):
        raise RuntimeError("secret internals sk-proj-ABCDEFGH12345678")
    llm.structured = boom
    r = await chat(authed, "hello there")
    assert r.status_code == 500 and r.json()["error"]["code"] == "assistant_workflow_failed"
    assert "sk-proj" not in r.text and "secret internals" not in r.text
    failure = db.execution_failures.docs[0] if hasattr(db.execution_failures, "docs") else await db.execution_failures.find_one({})
    assert "sk-proj" not in failure["detail"] and "[redacted]" in failure["detail"]


@pytest.mark.skipif(__import__("os").environ.get("TEST_MONGODB_URL") is not None, reason="fault injection needs the fake DB")
async def test_mongodb_outage_returns_503_without_stack_trace(authed, db):
    db.fail = True
    r = await authed.get("/api/v1/conversations")
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
    assert "simulated" not in r.text and "Traceback" not in r.text
    db.fail = False
    assert (await authed.get("/api/v1/conversations")).status_code == 200


# ---------------------------------------------------------------- idempotency / duplicates
async def test_retry_with_same_client_request_id_does_not_duplicate_after_failure(authed, llm):
    llm.fail_stream = LLMProviderError()
    key = "retry-key-1234567"
    failed = await chat(authed, "Explain what LangGraph is.", client_request_id=key)
    assert failed.status_code == 502
    cid = (await authed.get("/api/v1/conversations")).json()["items"][0]["id"]
    llm.fail_stream = None
    ok = await chat(authed, "Explain what LangGraph is.", cid, client_request_id=key)
    assert ok.status_code == 200
    roles = [m["role"] for m in (await messages_of(authed, cid))["items"]]
    assert roles == ["user", "assistant"]  # one user message, one answer


async def test_replaying_a_completed_request_returns_stored_answer_without_new_llm_calls(authed, llm, app):
    key = "replay-key-1234567"
    first = (await chat(authed, "Explain what LangGraph is.", client_request_id=key)).json()
    cid = first["conversation_id"]
    await app.state.container.title_service.drain()  # the async title call belongs to the first request
    llm.calls.clear()
    again = (await chat(authed, "Explain what LangGraph is.", cid, client_request_id=key)).json()
    assert again["message_id"] == first["message_id"] and again["response"] == first["response"]
    assert llm.calls == []
    assert len((await messages_of(authed, cid))["items"]) == 2


async def test_concurrent_requests_in_same_conversation_are_rejected_not_duplicated(authed, llm):
    cid = (await chat(authed, "first message")).json()["conversation_id"]
    gate = asyncio.Event()
    original = llm.stream

    async def slow_stream(messages):
        await gate.wait()
        async for chunk in original(messages):
            yield chunk
    llm.stream = slow_stream
    task = asyncio.create_task(chat(authed, "slow one", cid))
    await asyncio.sleep(0.05)
    duplicate = await chat(authed, "double click", cid)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "request_in_progress"
    gate.set()
    assert (await task).status_code == 200
    assert len((await messages_of(authed, cid))["items"]) == 4  # first pair + slow pair, no duplicate
    assert (await chat(authed, "after", cid)).status_code == 200  # lock released


# ---------------------------------------------------------------- titles
async def test_title_is_generated_asynchronously_without_delaying_the_reply(authed, llm, app):
    release = asyncio.Event()
    original = llm.complete

    async def slow_complete(messages):
        await release.wait()  # the title LLM call is stuck...
        return await original(messages)
    llm.complete = slow_complete
    first = await chat(authed, "Explain LangGraph conditional edges.")
    assert first.status_code == 200  # ...yet the reply was already returned
    cid = first.json()["conversation_id"]
    assert (await authed.get(f"/api/v1/conversations/{cid}")).json()["title"] == "Explain LangGraph conditional edges."
    release.set()
    await app.state.container.title_service.drain()
    assert (await authed.get(f"/api/v1/conversations/{cid}")).json()["title"] == "Understanding Test Topics"


async def test_generated_title_never_overwrites_manual_rename(authed, llm, app):
    release = asyncio.Event()
    original = llm.complete

    async def slow_complete(messages):
        await release.wait()
        return await original(messages)
    llm.complete = slow_complete
    cid = (await chat(authed, "Another topic entirely.")).json()["conversation_id"]
    await authed.patch(f"/api/v1/conversations/{cid}", json={"title": "My own title"})  # rename while title is pending
    release.set()
    await app.state.container.title_service.drain()
    assert (await authed.get(f"/api/v1/conversations/{cid}")).json()["title"] == "My own title"


async def test_title_failure_does_not_break_chat(authed, llm, app):
    llm.fail_complete = LLMProviderError()
    r = await chat(authed, "Explain what LangGraph is.")
    assert r.status_code == 200
    await app.state.container.title_service.drain()
    assert (await authed.get(f"/api/v1/conversations/{r.json()['conversation_id']}")).json()["title"].startswith("Explain")


# ---------------------------------------------------------------- classify endpoint, streaming, limits, graph
async def test_classify_intent_endpoint_does_not_persist(authed):
    r = await authed.post("/api/v1/assistant/classify-intent", json={"content": "I want to learn Python for two hours tomorrow."})
    assert r.status_code == 200
    body = r.json()
    assert body["intents"] == ["LEARNING", "PLANNER"] and body["target_agents"] == ["learning_agent", "planner_agent"]
    assert body["intent_reason"] and "execution_summary" in body
    assert (await authed.get("/api/v1/conversations")).json()["total"] == 0


async def test_classify_intent_is_rate_limited(db, llm):
    from app.main import create_app
    from tests.conftest import _make_client
    app = create_app(make_settings(rate_limit_enabled=True, rate_limit_classify_per_minute=2), db=db, llm=llm)
    async with app.router.lifespan_context(app), await _make_client(app) as c:
        await register(c)
        codes = [(await c.post("/api/v1/assistant/classify-intent", json={"content": "hi there"})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def _parse_sse(text: str):
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        events.append((lines["event"], json.loads(lines["data"])))
    return events


async def test_streaming_emits_conversation_intent_tokens_then_done(authed, llm):
    llm.reply = "Streaming works well"
    r = await authed.post(CHAT + "/stream", json={"content": "I spent ₹250 on lunch."})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(r.text)
    names = [n for n, _ in events]
    assert names[0] == "conversation" and names[1] == "intent" and names[-1] == "done"
    assert "".join(d["text"] for n, d in events if n == "token") == "Streaming works well"
    done = events[-1][1]
    assert done["primary_intent"] == "FINANCE" and done["response"] == "Streaming works well"
    saved = await messages_of(authed, done["conversation_id"])
    assert saved["items"][-1]["content"] == "Streaming works well"  # persisted after generation


async def test_streaming_failure_is_reported_as_error_event_and_user_message_kept(authed, llm):
    llm.fail_stream = LLMProviderError()
    r = await authed.post(CHAT + "/stream", json={"content": "Explain what LangGraph is."})
    events = _parse_sse(r.text)
    assert events[-1][0] == "error" and events[-1][1]["code"] == "llm_provider_error"
    cid = events[0][1]["conversation_id"]
    assert [m["role"] for m in (await messages_of(authed, cid))["items"]] == ["user"]


async def test_streaming_unknown_conversation_returns_http_404(authed):
    r = await authed.post(CHAT + "/stream", json={"content": "hi", "conversation_id": "507f1f77bcf86cd799439011"})
    assert r.status_code == 404


async def test_graph_executes_expected_node_sequences(app):
    """Verifies the workflow shape from the brief (§8.7) for both branches."""
    from app.graphs.assistant_graph import build_assistant_graph
    container = app.state.container
    graph = container.assistant_service._graph
    assert {"load_user_context", "load_history", "classify_intent", "validate_intent", "check_clarification",
            "generate_clarification", "route_request", "general_path", "agent_handoff", "generate_response",
            "save_response"} <= set(graph.get_graph().nodes)
    assert build_assistant_graph is not None


async def test_node_sequence_per_route(authed, llm, app):
    visited: list[str] = []
    graph = app.state.container.assistant_service._graph
    original = graph.astream

    def spy(state, **kw):
        async def gen():
            async for mode, chunk in original(state, stream_mode=["updates", "custom", "values"]):
                if mode == "updates":
                    visited.extend(chunk.keys())
                elif mode in kw["stream_mode"]:
                    yield mode, chunk
        return gen()
    graph.astream = spy  # type: ignore[method-assign]
    app.state.container.assistant_service._graph = graph
    await chat(authed, "Explain what LangGraph is.")
    general = list(visited); visited.clear()
    await chat(authed, "I spent ₹250 on lunch.")
    handoff = list(visited); visited.clear()
    await chat(authed, "add that")
    clarify = list(visited)
    base = ["load_user_context", "load_history", "classify_intent", "validate_intent", "check_clarification"]
    assert general == base + ["route_request", "general_path", "generate_response", "save_response"]
    assert handoff == base + ["route_request", "agent_handoff", "generate_response", "save_response"]
    assert clarify == base + ["generate_clarification", "save_response"]

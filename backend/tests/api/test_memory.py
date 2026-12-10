"""Memory agent (real tools, real persistence) through chat and REST."""
from datetime import timedelta

import pytest

from app.schemas.intent import Intent
from app.utils.time import utcnow
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_llm import make_intent
from tests.fakes.fake_tools import step

M = Intent.MEMORY


async def run(authed, llm, text, *steps, action=True):
    plan_for(llm, [M], *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


async def save(authed, content, **extra):
    r = await authed.post("/api/v1/memories", json={"content": content, **extra})
    assert r.status_code in (200, 201), r.text
    return r.json()


# ---------------------------------------------------------------- saving (brief scenario 7)
async def test_save_preference_stores_provenance_and_consent(authed, llm, db):
    body = await run(authed, llm, "Save that I prefer learning Python in the morning.",
                     step("s1", "MEMORY", "SAVE_MEMORY", content="I prefer learning Python in the morning",
                          category="Preference", topic="Learning Time"))
    assert body["execution_status"] == "executed" and 'Saved: "I prefer learning Python in the morning"' in body["response"]
    doc = await db.memories.find_one({})
    assert (doc["category"], doc["topic"], doc["confidence"]) == ("preference", "learning time", 1.0)
    assert doc["source"]["type"] == "agent" and doc["source"]["consent"] == "explicit_request"
    assert doc["source"]["conversation_id"] == body["conversation_id"] and doc["source"]["execution_id"] == body["execution"]["id"]
    assert doc["created_at"] and doc["deleted_at"] is None and doc["history"][0]["action"] == "created"


async def test_nothing_is_saved_without_an_explicit_request(authed, llm, db):
    body = await run(authed, llm, "I like tea", step("s1", "MEMORY", "SAVE_MEMORY", content="User likes tea"), action=False)
    assert body["execution_status"] == "awaiting_confirmation" and await db.memories.count_documents({}) == 0  # only after a confirmation


async def test_ordinary_conversation_is_never_stored_as_memory(authed, llm, db):
    llm.classifier = lambda m, h: make_intent([Intent.GENERAL], "chat")
    for text in ("My favourite colour is blue", "Explain recursion", "I live in Pune"):
        assert (await chat(authed, text)).status_code == 200
    assert await db.memories.count_documents({}) == 0


async def test_identical_memory_is_not_duplicated(authed, llm, db):
    await run(authed, llm, "remember", step("s1", "MEMORY", "SAVE_MEMORY", content="I am vegetarian"))
    again = await run(authed, llm, "remember again", step("s1", "MEMORY", "SAVE_MEMORY", content="  i am   Vegetarian! "))
    assert "I already had that saved" in again["response"] and await db.memories.count_documents({}) == 1


async def test_conflicting_statement_on_the_same_topic_is_not_silently_stored(authed, llm, db):
    await run(authed, llm, "r1", step("s1", "MEMORY", "SAVE_MEMORY", content="I study best at night", topic="study time"))
    body = await run(authed, llm, "r2", step("s1", "MEMORY", "SAVE_MEMORY", content="I study best in the morning", topic="Study Time"))
    assert body["execution"]["steps"][0]["error_code"] == "memory_conflict" and "Ask me to update it" in body["response"]
    assert await db.memories.count_documents({}) == 1
    fixed = await run(authed, llm, "r3", step("s1", "MEMORY", "UPDATE_MEMORY", memory="study best", content="I study best in the morning"))
    assert 'Updated: "I study best in the morning"' in fixed["response"]
    doc = await db.memories.find_one({})
    assert doc["content"] == "I study best in the morning" and doc["history"][-1]["previous_content"] == "I study best at night"


async def persisted_text(db, *collections):
    parts = []
    for name in collections:
        parts += [str(doc) for doc in await getattr(db, name).find({}).to_list(length=None)]
    return " ".join(parts)


@pytest.mark.parametrize("content,secret", [("my password is hunter2", "hunter2"),
                                            ("my card number is 4111 1111 1111 1111", "4111 1111 1111 1111"),
                                            ("my api key = sk-proj-abcdefghijklmnop", "sk-proj-abcdefghijklmnop")])
async def test_sensitive_data_is_refused_before_anything_is_stored(authed, llm, db, content, secret):
    body = await run(authed, llm, "remember this", step("s1", "MEMORY", "SAVE_MEMORY", content=content))
    assert body["execution"]["status"] == "FAILED" and body["execution"]["error_code"] == "sensitive_data_rejected"
    assert secret not in body["response"] and secret not in str(body["execution"])  # not echoed back to the user
    # ...and not persisted in ANY execution/memory collection (the user's own chat message is the only copy, by design)
    stored = await persisted_text(db, "executions", "execution_plans", "tool_execution_logs", "pending_confirmations", "memories")
    assert secret not in stored and await db.memories.count_documents({}) == 0


async def test_update_cannot_smuggle_sensitive_data_in(authed, llm, db):
    await save(authed, "I like green tea")
    body = await run(authed, llm, "change it", step("s1", "MEMORY", "UPDATE_MEMORY", memory="green tea", content="my password is hunter2"))
    assert body["execution"]["error_code"] == "sensitive_data_rejected"
    assert (await db.memories.find_one({}))["content"] == "I like green tea"
    assert "hunter2" not in await persisted_text(db, "executions", "execution_plans", "tool_execution_logs", "memories")


async def test_memory_limit_is_enforced(authed, db, app):
    from app.models.memory import Memory  # noqa: F401
    repo = app.state.container.memory_service._memories
    user_id = (await db.users.find_one({}))["_id"]
    for n in range(200):
        await repo.create(user_id, {"content": f"fact number {n}", "content_key": f"fact number {n}", "category": "fact",
                                    "topic": None, "source": {}, "confidence": 1.0})
    r = await authed.post("/api/v1/memories", json={"content": "one too many"})
    assert r.status_code == 422 and "limit" in r.json()["error"]["message"]


# ---------------------------------------------------------------- retrieval
async def test_retrieve_returns_only_relevant_memories(authed, llm):
    await save(authed, "I prefer learning Python in the morning", category="preference")
    await save(authed, "My sister Priya lives in Mumbai", category="relationship")
    await save(authed, "I am allergic to peanuts", category="fact")
    body = await run(authed, llm, "When do I like to study Python?", step("s1", "MEMORY", "RETRIEVE_MEMORY", query="when do I study python"), action=False)
    assert "learning Python in the morning" in body["response"] and "Priya" not in body["response"] and "peanuts" not in body["response"]
    none = await run(authed, llm, "What is my car?", step("s1", "MEMORY", "RETRIEVE_MEMORY", query="which car do I drive"), action=False)
    assert "don't have anything saved that is relevant" in none["response"]


async def test_search_filters_by_category_and_text(authed):
    await save(authed, "I prefer dark mode", category="preference")
    await save(authed, "I was born in Pune", category="fact")
    assert (await authed.get("/api/v1/memories?category=preference")).json()["total"] == 1
    assert [m["content"] for m in (await authed.get("/api/v1/memories?q=pune")).json()["items"]] == ["I was born in Pune"]
    assert (await authed.get("/api/v1/memories?category=nonsense")).status_code == 422


# ---------------------------------------------------------------- deletion
async def test_forgetting_is_a_soft_delete_purged_after_30_days(authed, llm, db):
    await save(authed, "I dislike cilantro")
    body = await run(authed, llm, "Forget that I dislike cilantro", step("s1", "MEMORY", "DELETE_MEMORY", memory="cilantro"))
    assert 'Forgot: "I dislike cilantro"' in body["response"] and body["execution_status"] == "executed"  # no confirmation: reversible
    doc = await db.memories.find_one({})
    assert doc["deleted_at"] is not None and timedelta(days=29) < doc["purge_at"] - utcnow() <= timedelta(days=30)
    assert (await authed.get("/api/v1/memories")).json()["total"] == 0
    again = await run(authed, llm, "Forget again", step("s1", "MEMORY", "DELETE_MEMORY", memory="cilantro"))
    assert again["execution"]["steps"][0]["error_code"] == "record_not_found"


# ---------------------------------------------------------------- REST + isolation
async def test_rest_lifecycle_and_validation(authed):
    created = await authed.post("/api/v1/memories", json={"content": "I run on Sundays", "category": "Fact"})
    assert created.status_code == 201 and created.json()["item"]["source"] == "api"
    mid = created.json()["item"]["id"]
    assert (await authed.post("/api/v1/memories", json={"content": "I run on Sundays"})).status_code == 200  # duplicate
    assert (await authed.patch(f"/api/v1/memories/{mid}", json={"content": "I run on Saturdays"})).json()["content"] == "I run on Saturdays"
    assert (await authed.patch(f"/api/v1/memories/{mid}", json={})).status_code == 422
    assert (await authed.post("/api/v1/memories", json={"content": "x"})).status_code == 422
    assert (await authed.post("/api/v1/memories", json={"content": "my password is hunter2"})).status_code == 422
    assert (await authed.delete(f"/api/v1/memories/{mid}")).status_code == 204
    assert (await authed.delete(f"/api/v1/memories/{mid}")).json()["error"]["code"] == "memory_not_found"


async def test_memories_are_private_to_each_user(authed, llm, make_client):
    mid = (await save(authed, "Alice's secret hobby is chess"))["item"]["id"]
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    assert (await mallory.get("/api/v1/memories")).json()["total"] == 0
    assert (await mallory.patch(f"/api/v1/memories/{mid}", json={"content": "pwned memory"})).status_code == 404
    assert (await mallory.delete(f"/api/v1/memories/{mid}")).status_code == 404
    plan_for(llm, [M], step("s1", "MEMORY", "RETRIEVE_MEMORY", query="hobby chess"))
    body = (await chat(mallory, "what is my hobby?")).json()
    assert "chess" not in body["response"]
    assert (await authed.get("/api/v1/memories")).json()["items"][0]["content"].endswith("chess")


async def test_memory_endpoints_require_authentication(client):
    assert (await client.get("/api/v1/memories")).status_code == 401

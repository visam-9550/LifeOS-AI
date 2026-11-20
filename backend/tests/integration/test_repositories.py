"""Repository behaviour. Runs on the in-memory fake, or on real MongoDB when TEST_MONGODB_URL is set
(which additionally verifies the real unique/partial/TTL indexes)."""
import os

import pytest
from bson import ObjectId

from app.core.errors import EmailAlreadyExistsError
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.utils.time import utcnow
from datetime import timedelta

REAL_DB = bool(os.environ.get("TEST_MONGODB_URL"))


async def test_unique_normalized_email(db):
    users = UserRepository(db)
    await users.create("A One", "Dup@Example.com ", "h")
    with pytest.raises(EmailAlreadyExistsError):
        await users.create("A Two", "dup@example.com", "h")
    assert (await users.get_by_email(" DUP@example.COM")).full_name == "A One"


async def test_conversations_and_messages_are_user_scoped(db):
    users, convs, msgs = UserRepository(db), ConversationRepository(db), MessageRepository(db)
    alice, bob = await users.create("Alice A", "a@example.com", "h"), await users.create("Bob B", "b@example.com", "h")
    conv = await convs.create(alice.id, "Alice chat")
    await msgs.create_user_message(alice.id, conv.id, "secret", None)
    assert await convs.get(bob.id, conv.id) is None
    assert await convs.update(bob.id, conv.id, {"title": "x"}) is None
    assert await convs.delete(bob.id, conv.id) is False
    assert (await msgs.list_page(bob.id, conv.id, limit=10, before=None))[0] == []
    assert await msgs.recent(bob.id, conv.id, 10) == []
    assert (await convs.list_page(bob.id, page=1, page_size=10, status=None, search=None))[1] == 0
    assert await convs.get(alice.id, conv.id) is not None


async def test_delete_conversation_cascades_messages(db):
    users, convs, msgs = UserRepository(db), ConversationRepository(db), MessageRepository(db)
    u = await users.create("Alice A", "a@example.com", "h")
    conv = await convs.create(u.id, "t")
    await msgs.create_user_message(u.id, conv.id, "hi", None)
    assert await convs.delete(u.id, conv.id) is True
    assert await msgs.count(u.id, conv.id) == 0


async def test_message_cursor_pagination_ordering(db):
    users, convs, msgs = UserRepository(db), ConversationRepository(db), MessageRepository(db)
    u = await users.create("Alice A", "a@example.com", "h")
    conv = await convs.create(u.id, "t")
    for i in range(7):
        await msgs.create_user_message(u.id, conv.id, f"m{i}", None)
    page, more = await msgs.list_page(u.id, conv.id, limit=3, before=None)
    assert [m.content for m in page] == ["m4", "m5", "m6"] and more
    older, more = await msgs.list_page(u.id, conv.id, limit=3, before=page[0].id)
    assert [m.content for m in older] == ["m1", "m2", "m3"] and more
    oldest, more = await msgs.list_page(u.id, conv.id, limit=3, before=older[0].id)
    assert [m.content for m in oldest] == ["m0"] and not more


async def test_client_request_id_lookup_and_duplicate_safety(db):
    users, convs, msgs = UserRepository(db), ConversationRepository(db), MessageRepository(db)
    u = await users.create("Alice A", "a@example.com", "h")
    conv = await convs.create(u.id, "t")
    first = await msgs.create_user_message(u.id, conv.id, "hello", "req-12345678")
    again = await msgs.create_user_message(u.id, conv.id, "hello", "req-12345678")  # unique index -> returns existing
    assert again.id == first.id and await msgs.count(u.id, conv.id) == 1
    assert (await msgs.get_by_client_request_id(u.id, conv.id, "req-12345678")).id == first.id


async def test_refresh_session_rotation_and_revocation(db):
    users, sessions = UserRepository(db), SessionRepository(db)
    u = await users.create("Alice A", "a@example.com", "h")
    s = await sessions.create(u.id, "hash-1", utcnow() + timedelta(hours=1), False, "ua")
    assert (await sessions.rotate("hash-1", "hash-2", utcnow() + timedelta(hours=1))).id == s.id
    assert await sessions.rotate("hash-1", "hash-3", utcnow() + timedelta(hours=1)) is None  # old token is dead
    assert await sessions.get_active_by_token_hash("hash-2") is not None
    await sessions.revoke(s.id)
    assert await sessions.get_active(s.id) is None
    expired = await sessions.create(u.id, "hash-x", utcnow() - timedelta(seconds=1), False, None)
    assert await sessions.get_active(expired.id) is None


async def test_search_title_is_escaped(db):
    users, convs = UserRepository(db), ConversationRepository(db)
    u = await users.create("Alice A", "a@example.com", "h")
    await convs.create(u.id, "Budget (2026)")
    assert (await convs.list_page(u.id, page=1, page_size=5, status=None, search="(2026)"))[1] == 1
    assert (await convs.list_page(u.id, page=1, page_size=5, status=None, search=".*"))[1] == 0


@pytest.mark.skipif(not REAL_DB, reason="index inspection requires a real MongoDB (set TEST_MONGODB_URL)")
async def test_real_indexes_exist_and_are_enforced(db):
    names = {coll: set((await getattr(db, coll).index_information())) for coll in
             ("users", "conversations", "messages", "sessions")}
    assert "uniq_email" in names["users"] and "user_updated" in names["conversations"]
    assert {"conv_created", "user_created", "uniq_client_request"} <= names["messages"]
    assert {"uniq_token_hash", "ttl_expires"} <= names["sessions"]

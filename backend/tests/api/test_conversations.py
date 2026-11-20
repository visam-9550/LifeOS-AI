from tests.conftest import register


async def _create(client, title="Chat"):
    r = await client.post("/api/v1/conversations", json={"title": title})
    assert r.status_code == 201
    return r.json()


async def test_create_get_rename_archive_delete(authed):
    c = authed
    conv = await _create(c, "Trip planning")
    assert conv["title"] == "Trip planning" and conv["status"] == "active"
    assert (await c.get(f"/api/v1/conversations/{conv['id']}")).json()["id"] == conv["id"]
    renamed = await c.patch(f"/api/v1/conversations/{conv['id']}", json={"title": "  Holiday   plan "})
    assert renamed.json()["title"] == "Holiday plan"
    archived = await c.patch(f"/api/v1/conversations/{conv['id']}", json={"status": "archived"})
    assert archived.json()["status"] == "archived"
    assert (await c.get("/api/v1/conversations?status=active")).json()["total"] == 0
    assert (await c.get("/api/v1/conversations?status=archived")).json()["total"] == 1
    assert (await c.delete(f"/api/v1/conversations/{conv['id']}")).status_code == 204
    assert (await c.get(f"/api/v1/conversations/{conv['id']}")).status_code == 404


async def test_pagination_search_and_ordering(authed):
    c = authed
    for i in range(7):
        await _create(c, f"Chat number {i}")
    await _create(c, "Python (basics)")
    page1 = (await c.get("/api/v1/conversations?page=1&page_size=3")).json()
    page3 = (await c.get("/api/v1/conversations?page=3&page_size=3")).json()
    assert page1["total"] == 8 and len(page1["items"]) == 3 and page1["has_more"] is True
    assert len(page3["items"]) == 2 and page3["has_more"] is False
    assert page1["items"][0]["title"] == "Python (basics)"  # most recently updated first
    assert (await c.get("/api/v1/conversations?q=python")).json()["total"] == 1
    assert (await c.get("/api/v1/conversations?q=(basics)")).json()["total"] == 1  # regex chars are literal
    assert (await c.get("/api/v1/conversations?q=.*")).json()["total"] == 0  # not interpreted as regex
    assert (await c.get("/api/v1/conversations?page_size=1000")).status_code == 422


async def test_invalid_identifiers_rejected_at_boundary(authed):
    for bad in ("not-an-id", "123", "%7B%22%24ne%22%3A1%7D"):
        r = await authed.get(f"/api/v1/conversations/{bad}")
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_id"
    assert (await authed.get("/api/v1/conversations/507f1f77bcf86cd799439011/messages?before=zzz")).status_code in (404, 422)


async def test_update_requires_something_and_validates(authed):
    conv = await _create(authed)
    assert (await authed.patch(f"/api/v1/conversations/{conv['id']}", json={})).status_code == 422
    assert (await authed.patch(f"/api/v1/conversations/{conv['id']}", json={"title": "   "})).status_code == 422
    assert (await authed.patch(f"/api/v1/conversations/{conv['id']}", json={"status": "deleted"})).status_code == 422


async def test_cross_user_access_is_denied_everywhere(client, make_client):
    await register(client, email="alice@example.com")
    alice_conv = await _create(client, "Alice secret plans")
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")

    cid = alice_conv["id"]
    for r in [await bob.get(f"/api/v1/conversations/{cid}"),
              await bob.patch(f"/api/v1/conversations/{cid}", json={"title": "hacked"}),
              await bob.delete(f"/api/v1/conversations/{cid}"),
              await bob.get(f"/api/v1/conversations/{cid}/messages")]:
        assert r.status_code == 404 and r.json()["error"]["code"] == "conversation_not_found"  # no existence leak
    assert (await bob.get("/api/v1/conversations")).json()["total"] == 0
    assert (await bob.get("/api/v1/conversations?q=secret")).json()["total"] == 0
    # Bob cannot send into Alice's conversation either
    send = await bob.post("/api/v1/assistant/chat", json={"conversation_id": cid, "content": "hello"})
    assert send.status_code == 404
    # ...and Alice's data is untouched
    still = (await client.get(f"/api/v1/conversations/{cid}")).json()
    assert still["title"] == "Alice secret plans"


async def test_user_id_in_body_is_ignored(client, make_client):
    await register(client, email="alice@example.com")
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    me = (await bob.get("/api/v1/auth/me")).json()["id"]
    alice_id = (await client.get("/api/v1/auth/me")).json()["id"]
    r = await bob.post("/api/v1/conversations", json={"title": "mine", "user_id": alice_id})
    assert r.status_code == 201
    assert (await client.get("/api/v1/conversations")).json()["total"] == 0
    assert (await bob.get("/api/v1/conversations")).json()["total"] == 1 and me != alice_id

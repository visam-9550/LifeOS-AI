"""Module 5 Phases 1-2: provider abstraction, OAuth (state, PKCE, redirects), encrypted credentials, token refresh, account management."""
import asyncio
import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.errors import EmailReauthRequiredError, EmailScopeError, ProviderNotConnectedError
from app.mail import oauth
from app.mail.crypto import CredentialDecryptionError, TokenCipher, generate_key
from app.mail.providers.base import AccountIdentity, AccountRef
from app.utils.time import utcnow
from tests.conftest import register
from tests.fakes.fake_mail import COMPOSE, READ, SCOPE_BASE, FakeProvider, connect_account, state_from

E = "/api/v1/email"


async def start(client, **params):
    r = await client.get(f"{E}/oauth/gmail/authorize", params=params)
    assert r.status_code == 200, r.text
    return r.json()["authorization_url"]


async def callback(client, state, code="auth-code", **extra):
    return await client.get(f"{E}/oauth/gmail/callback", params={"code": code, "state": state, **extra}, follow_redirects=False)


def location(resp) -> str:
    return resp.headers["location"]


# ---------------------------------------------------------------- listing / configuration
async def test_accounts_start_empty_and_report_configuration(authed, fake_mail):
    body = (await authed.get(f"{E}/accounts")).json()
    assert body["items"] == [] and body["configured"] is True and body["providers"] == ["gmail"] and body["max_accounts"] == 3


async def test_connecting_is_impossible_without_a_google_client(authed, app, fake_mail):
    accounts = app.state.container.mail.accounts
    accounts._s = accounts._s.model_copy(update={"google_oauth_client_id": None})
    assert (await authed.get(f"{E}/accounts")).json()["configured"] is False
    r = await authed.get(f"{E}/oauth/gmail/authorize")
    assert r.status_code == 503 and r.json()["error"]["code"] == "email_provider_not_configured"


# ---------------------------------------------------------------- authorize
async def test_authorize_builds_a_pkce_protected_url_and_stores_only_the_state_hash(authed, fake_mail, db):
    url = await start(authed, access="read_write", return_to="/email?tab=x")
    q = parse_qs(urlparse(url).query)
    state, challenge = q["state"][0], q["challenge"][0]
    assert q["redirect_uri"][0] == "http://localhost:8000/api/v1/email/oauth/gmail/callback"
    stored = await db.email_oauth_states.find_one({})
    assert stored["state_hash"] == hashlib.sha256(state.encode()).hexdigest() and state not in str(stored)
    expected = base64.urlsafe_b64encode(hashlib.sha256(stored["verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected and stored["return_to"] == "/email?tab=x"
    assert 590 <= (stored["expires_at"] - utcnow()).total_seconds() <= 601


async def test_authorize_never_redirects_off_site(authed, fake_mail, db):
    await start(authed, return_to="https://evil.example.com/steal")
    assert (await db.email_oauth_states.find_one({}))["return_to"] == "/email"


async def test_authorize_without_a_session_is_401(make_client, fake_mail):
    anon = await make_client()
    assert (await anon.get(f"{E}/oauth/gmail/authorize")).status_code == 401
    assert (await anon.get(f"{E}/accounts")).status_code == 401


# ---------------------------------------------------------------- callback
async def test_a_full_connect_stores_metadata_and_only_encrypted_tokens(authed, fake_mail, db):
    account = await connect_account(authed, fake_mail, "alice.work@example.com")
    assert (account["provider"], account["status"], account["access"], account["capabilities"]) == ("gmail", "active", "read_write", ["compose", "read"])
    listing = (await authed.get(f"{E}/accounts")).text
    assert "fake-access-token" not in listing and "fake-refresh-token" not in listing and "access_enc" not in listing
    conn = await db.email_connections.find_one({})
    assert "token" not in str(conn).lower() or "token" not in "".join(conn.keys())
    creds = await db.email_credentials.find_one({})
    assert "fake-access-token-1" not in str(creds) and "fake-refresh-token-1" not in str(creds)  # ciphertext only
    assert creds["access_enc"] != "fake-access-token-1" and creds["connection_id"] == conn["_id"]
    call = next(c for c in fake_mail.calls if c[0] == "exchange_code")
    assert call[1] == "auth-code" and len(call[2]) >= 43  # the PKCE verifier reached the provider


async def test_the_redirect_after_connecting_is_to_the_app_only(authed, fake_mail):
    state = state_from(await start(authed, return_to="/email?tab=accounts"))
    r = await callback(authed, state)
    assert r.status_code == 302 and location(r).startswith("http://localhost:3000/email") and location(r).endswith("connected=1")


@pytest.mark.parametrize("make_state", ["garbage", "", "a" * 43])
async def test_unknown_states_are_rejected(authed, fake_mail, make_state):
    r = await callback(authed, make_state or "x")
    assert "error=email_oauth_invalid_state" in location(r)
    assert (await authed.get(f"{E}/accounts")).json()["items"] == []
    assert not any(c[0] == "exchange_code" for c in fake_mail.calls)  # the code was never even exchanged


async def test_a_state_works_exactly_once(authed, fake_mail):
    state = state_from(await start(authed))
    assert "connected=1" in location(await callback(authed, state))
    assert "error=email_oauth_invalid_state" in location(await callback(authed, state))
    assert len((await authed.get(f"{E}/accounts")).json()["items"]) == 1


async def test_concurrent_callbacks_with_one_state_connect_once(authed, fake_mail):
    state = state_from(await start(authed))
    results = await asyncio.gather(*[callback(authed, state) for _ in range(4)])
    assert sum("connected=1" in location(r) for r in results) == 1
    assert len((await authed.get(f"{E}/accounts")).json()["items"]) == 1


async def test_another_users_state_is_useless(authed, fake_mail, make_client):
    state = state_from(await start(authed))
    mallory = await make_client()
    await register(mallory, email="mallory@example.com", name="Mallory M")
    assert "error=email_oauth_invalid_state" in location(await callback(mallory, state))
    assert (await mallory.get(f"{E}/accounts")).json()["items"] == []
    assert (await authed.get(f"{E}/accounts")).json()["items"] == []  # the state was burned by the attempt


async def test_an_expired_state_is_rejected(authed, fake_mail, db):
    state = state_from(await start(authed))
    doc = await db.email_oauth_states.find_one({})
    await db.email_oauth_states.update_one({"_id": doc["_id"]}, {"$set": {"expires_at": utcnow() - timedelta(seconds=1)}})
    assert "error=email_oauth_invalid_state" in location(await callback(authed, state))
    assert (await authed.get(f"{E}/accounts")).json()["items"] == []


async def test_denying_access_connects_nothing(authed, fake_mail):
    state = state_from(await start(authed))
    r = await authed.get(f"{E}/oauth/gmail/callback", params={"error": "access_denied", "state": state}, follow_redirects=False)
    assert "error=access_denied" in location(r) and (await authed.get(f"{E}/accounts")).json()["items"] == []


async def test_a_callback_without_a_session_asks_to_sign_in_again(authed, fake_mail, make_client):
    state = state_from(await start(authed))
    anon = await make_client()
    r = await callback(anon, state)
    assert r.status_code == 302 and "error=session_expired" in location(r)
    assert "connected=1" in location(await callback(authed, state))  # the owner can still finish


async def test_least_privilege_a_read_only_connection(authed, fake_mail, app):
    account = await connect_account(authed, fake_mail, "ro@example.com", access="read")
    assert account["access"] == "read" and account["capabilities"] == ["read"]
    accounts = app.state.container.mail.accounts
    user = await app.state.container.db.users.find_one({})
    assert (await accounts.resolve(user["_id"], "ro@example.com", need="read")).email == "ro@example.com"
    with pytest.raises(EmailScopeError):
        await accounts.resolve(user["_id"], "ro@example.com", need="compose")
    assert fake_mail.calls[0][1] == "read"  # only the read scope set was requested from the provider


async def test_a_grant_without_read_access_is_refused(authed, fake_mail):
    fake_mail.grant_scopes = [*SCOPE_BASE]
    state = state_from(await start(authed))
    assert "error=email_scope_missing" in location(await callback(authed, state))
    assert (await authed.get(f"{E}/accounts")).json()["items"] == []


async def test_reconnecting_the_same_address_updates_instead_of_duplicating(authed, fake_mail, app):
    first = await connect_account(authed, fake_mail, "same@example.com", access="read")
    user = await app.state.container.db.users.find_one({})
    await app.state.container.mail.tokens.mark_needs_reauth(user["_id"], __import__("bson").ObjectId(first["id"]), "authorization_revoked")
    assert (await authed.get(f"{E}/accounts")).json()["items"][0]["needs_reauth"] is True
    again = await connect_account(authed, fake_mail, "same@example.com", access="read_write")
    assert again["id"] == first["id"] and again["status"] == "active" and again["access"] == "read_write" and again["needs_reauth"] is False
    assert len((await authed.get(f"{E}/accounts")).json()["items"]) == 1


async def test_the_account_limit_is_enforced(authed, fake_mail):
    for n in range(3):
        await connect_account(authed, fake_mail, f"acct{n}@example.com")
    fake_mail.identity = AccountIdentity(email="acct3@example.com")
    state = state_from(await start(authed))
    assert "error=email_account_unusable" in location(await callback(authed, state))
    assert len((await authed.get(f"{E}/accounts")).json()["items"]) == 3
    await connect_account(authed, fake_mail, "acct1@example.com")  # an existing address can still reconnect


# ---------------------------------------------------------------- disconnect
async def test_disconnect_revokes_deletes_credentials_and_hides_the_account(authed, fake_mail, db):
    account = await connect_account(authed, fake_mail)
    assert (await authed.delete(f"{E}/accounts/{account['id']}")).status_code == 204
    assert fake_mail.revoke_calls == ["fake-refresh-token-1"]
    assert await db.email_credentials.count_documents({}) == 0
    assert (await authed.get(f"{E}/accounts")).json()["items"] == []
    assert (await db.email_connections.find_one({}))["status"] == "disconnected"
    assert (await authed.delete(f"{E}/accounts/{account['id']}")).status_code == 404


async def test_disconnect_succeeds_even_if_the_provider_cannot_revoke(authed, fake_mail, db):
    account = await connect_account(authed, fake_mail)

    async def boom(token):
        raise RuntimeError("network down")
    fake_mail.revoke = boom
    assert (await authed.delete(f"{E}/accounts/{account['id']}")).status_code == 204
    assert await db.email_credentials.count_documents({}) == 0  # local credentials are gone regardless


async def test_accounts_are_private_to_their_owner(authed, fake_mail, make_client):
    account = await connect_account(authed, fake_mail)
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert (await bob.get(f"{E}/accounts")).json()["items"] == []
    assert (await bob.delete(f"{E}/accounts/{account['id']}")).status_code == 404
    assert len((await authed.get(f"{E}/accounts")).json()["items"]) == 1


# ---------------------------------------------------------------- tokens
async def ref_for(app, account) -> tuple:
    c = app.state.container
    user = await c.db.users.find_one({})
    doc = await c.mail.connections.get(user["_id"], __import__("bson").ObjectId(account["id"]))
    return user, c.mail.accounts.ref(doc), c


async def test_a_valid_token_is_served_without_refreshing(authed, fake_mail, app):
    account = await connect_account(authed, fake_mail)
    _, ref, c = await ref_for(app, account)
    assert await c.mail.tokens.access_token(ref) == "fake-access-token-1" and fake_mail.refreshes == 0


async def test_an_expired_token_is_refreshed_once_even_under_concurrency(authed, fake_mail, app, db):
    account = await connect_account(authed, fake_mail)
    _, ref, c = await ref_for(app, account)
    creds = await db.email_credentials.find_one({})
    await db.email_credentials.update_one({"_id": creds["_id"]}, {"$set": {"expires_at": utcnow() - timedelta(minutes=5)}})
    tokens = await asyncio.gather(*[c.mail.tokens.access_token(ref) for _ in range(5)])
    assert set(tokens) == {"fake-access-token-r1"} and fake_mail.refreshes == 1
    again = await c.mail.tokens.access_token(ref)
    assert again == "fake-access-token-r1" and fake_mail.refreshes == 1  # the refreshed token was stored (encrypted)


async def test_a_revoked_grant_marks_the_account_for_reconnection(authed, fake_mail, app, db):
    account = await connect_account(authed, fake_mail)
    user, ref, c = await ref_for(app, account)
    creds = await db.email_credentials.find_one({})
    await db.email_credentials.update_one({"_id": creds["_id"]}, {"$set": {"expires_at": utcnow() - timedelta(minutes=5)}})
    fake_mail.revoked = True
    with pytest.raises(EmailReauthRequiredError):
        await c.mail.tokens.access_token(ref)
    shown = (await authed.get(f"{E}/accounts")).json()["items"][0]
    assert shown["status"] == "needs_reauth" and shown["needs_reauth"] is True and shown["last_error"] == "authorization_revoked"
    with pytest.raises(EmailReauthRequiredError):
        await c.mail.accounts.resolve(user["_id"], None)  # nothing will use an account that needs reconnecting


async def test_unreadable_credentials_force_a_reconnect_not_a_crash(authed, fake_mail, app):
    account = await connect_account(authed, fake_mail)
    _, ref, c = await ref_for(app, account)
    c.mail.credentials._cipher = TokenCipher([generate_key().encode()])  # the key was lost
    with pytest.raises(EmailReauthRequiredError):
        await c.mail.tokens.access_token(ref)
    assert (await authed.get(f"{E}/accounts")).json()["items"][0]["last_error"] == "credentials_unreadable"


# ---------------------------------------------------------------- choosing an account
async def test_account_resolution_rules(authed, fake_mail, app):
    c = app.state.container
    await authed.get(f"{E}/accounts")
    user = await c.db.users.find_one({})
    with pytest.raises(ProviderNotConnectedError):
        await c.mail.accounts.resolve(user["_id"])
    await connect_account(authed, fake_mail, "one@example.com")
    assert (await c.mail.accounts.resolve(user["_id"])).email == "one@example.com"  # the only account needs no hint
    await connect_account(authed, fake_mail, "two@example.com")
    with pytest.raises(Exception, match="several email accounts"):
        await c.mail.accounts.resolve(user["_id"])
    assert (await c.mail.accounts.resolve(user["_id"], "two")).email == "two@example.com"
    with pytest.raises(Exception, match="None of your connected accounts"):
        await c.mail.accounts.resolve(user["_id"], "nobody@else.com")


async def test_provider_status_follows_real_connections(authed, fake_mail, app):
    c = app.state.container
    user = await c.db.users.find_one({})
    status = c.agents  # noqa: F841  (the permission engine uses the same object)
    from app.services.mail.status import EmailProviderStatus
    st = EmailProviderStatus(c.mail.connections)
    assert await st.is_connected(user["_id"], "email") is False
    await connect_account(authed, fake_mail)
    assert await st.is_connected(user["_id"], "email") is True and await st.is_connected(user["_id"], "calendar") is False


# ---------------------------------------------------------------- pure rules
def test_token_cipher_roundtrip_rotation_and_wrong_key():
    k1, k2 = generate_key().encode(), generate_key().encode()
    old = TokenCipher([k1])
    token = old.encrypt("secret-value")
    assert token != "secret-value" and old.decrypt(token) == "secret-value"
    rotated = TokenCipher([k2, k1])  # new key in front, old key still readable
    assert rotated.decrypt(token) == "secret-value"
    fresh = rotated.rotate(token)
    assert TokenCipher([k2]).decrypt(fresh) == "secret-value"
    with pytest.raises(CredentialDecryptionError):
        TokenCipher([k2]).decrypt(token)


def test_state_pkce_and_redirect_rules():
    raw, hashed = oauth.new_state()
    assert len(raw) >= 43 and hashed == oauth.hash_state(raw) and raw not in hashed
    verifier, challenge = oauth.pkce_pair()
    assert 43 <= len(verifier) <= 128 and challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert oauth.new_state()[0] != raw
    for bad in (None, "", "https://evil.com", "//evil.com", "/\\evil.com", "javascript:alert(1)", "evil", "/ok\r\nSet-Cookie: x"):
        assert oauth.safe_return_to(bad) == "/email", bad
    assert oauth.safe_return_to("/email?tab=drafts") == "/email?tab=drafts"
    assert oauth.redirect_uri_is_valid("http://localhost:8000/cb") and not oauth.redirect_uri_is_valid("javascript:alert(1)") and not oauth.redirect_uri_is_valid("https://x/cb#frag")


def test_account_ref_capabilities():
    full = AccountRef(connection_id="c", user_id="u", email="a@b.com", scopes=[READ, COMPOSE])
    assert full.capabilities == {"read", "compose"} and full.can_compose
    assert AccountRef(connection_id="c", user_id="u", email="a@b.com", scopes=[READ]).capabilities == {"read"}
    assert AccountRef(connection_id="c", user_id="u", email="a@b.com", scopes=[]).capabilities == set()

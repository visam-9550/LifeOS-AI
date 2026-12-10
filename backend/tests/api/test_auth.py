import jwt

from tests.conftest import STRONG_PASSWORD, make_settings, register


async def test_successful_registration_sets_secure_cookies_and_hides_hash(client, db):
    r = await register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "alice@example.com" and body["user"]["preferences"]["theme"] == "system"
    assert "password" not in r.text and "hash" not in r.text
    set_cookie = " ".join(r.headers.get_list("set-cookie")).lower()
    assert "access_token=" in set_cookie and "refresh_token=" in set_cookie
    for line in r.headers.get_list("set-cookie"):
        if line.startswith(("access_token", "refresh_token")):
            assert "httponly" in line.lower() and "samesite=lax" in line.lower()
    assert "path=/api/v1/auth" in set_cookie  # refresh cookie is scoped to auth endpoints
    stored = db.users.docs[0] if hasattr(db.users, "docs") else await db.users.find_one({})
    assert stored["password_hash"].startswith("$argon2id$") and stored["email"] == "alice@example.com"


async def test_email_is_normalized_and_duplicate_registration_rejected(client):
    assert (await register(client, email="Alice@Example.com")).status_code == 201
    dup = await register(client, email="  alice@EXAMPLE.com ")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "email_exists"


async def test_registration_validation_errors_are_meaningful_and_do_not_echo_password(client):
    r = await client.post("/api/v1/auth/register", json={"full_name": "A", "email": "not-an-email", "password": "weak",
                                                         "confirm_password": "weak"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error" and {d["field"] for d in err["details"]} >= {"full_name", "email", "password"}
    assert '"input"' not in r.text  # submitted values are never echoed back


async def test_successful_login_and_me(client):
    await register(client)
    client.cookies.clear()
    r = await client.post("/api/v1/auth/login", json={"email": "ALICE@example.com", "password": STRONG_PASSWORD}, csrf=False)
    assert r.status_code == 200
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["full_name"] == "Alice Example" and me.json()["is_active"] is True


async def test_incorrect_password_and_unknown_email_are_indistinguishable(client):
    await register(client)
    client.cookies.clear()
    bad_pw = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Wrong-pass1!"}, csrf=False)
    no_user = await client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "Wrong-pass1!"}, csrf=False)
    assert bad_pw.status_code == no_user.status_code == 401
    assert bad_pw.json()["error"]["code"] == no_user.json()["error"]["code"] == "invalid_credentials"
    assert bad_pw.json()["error"]["message"] == no_user.json()["error"]["message"]
    assert "access_token" not in bad_pw.headers.get("set-cookie", "")


async def test_protected_routes_reject_unauthenticated_requests(client):
    for method, path in [("GET", "/api/v1/auth/me"), ("GET", "/api/v1/conversations"), ("POST", "/api/v1/conversations"),
                         ("POST", "/api/v1/assistant/chat"), ("POST", "/api/v1/assistant/classify-intent"),
                         ("GET", "/api/v1/users/me")]:
        r = await client.request(method, path, json={"content": "hi"} if method == "POST" else None, csrf=False)
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "unauthorized"


async def test_forged_and_wrong_secret_tokens_rejected(client):
    other = make_settings(secret_key="a-totally-different-secret-key-32chars!!")
    from app.core.security import create_access_token
    forged = create_access_token("507f1f77bcf86cd799439011", "507f1f77bcf86cd799439012", other)
    client.cookies.set("access_token", forged)
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_expired_access_token_returns_token_expired_then_refresh_recovers(app, client):
    await register(client)
    app.state.container.settings.access_token_ttl_minutes = -1  # next minted token is already expired
    refreshed = await client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_expired"
    app.state.container.settings.access_token_ttl_minutes = 15
    assert (await client.post("/api/v1/auth/refresh")).status_code == 200
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_refresh_rotates_token_and_old_one_stops_working(client):
    await register(client)
    old_refresh = client.cookies.get("refresh_token", path="/api/v1/auth")
    assert (await client.post("/api/v1/auth/refresh")).status_code == 200
    new_refresh = client.cookies.get("refresh_token", path="/api/v1/auth")
    assert new_refresh and new_refresh != old_refresh
    client.cookies.set("refresh_token", old_refresh, path="/api/v1/auth")  # replay the stolen/old token
    replay = await client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401


async def test_logout_revokes_session_even_if_cookies_are_replayed(client):
    await register(client)
    access, csrf = client.cookies.get("access_token"), client.cookies.get("csrf_token")
    refresh = client.cookies.get("refresh_token", path="/api/v1/auth")
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert client.cookies.get("access_token") is None  # cookies cleared in the browser
    client.cookies.set("access_token", access)
    client.cookies.set("csrf_token", csrf)
    client.cookies.set("refresh_token", refresh, path="/api/v1/auth")
    assert (await client.get("/api/v1/auth/me")).status_code == 401  # session revoked server-side
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_csrf_required_for_mutations_with_cookie_session(client):
    await register(client)
    missing = await client.post("/api/v1/conversations", json={"title": "x"}, csrf=False)
    assert missing.status_code == 403 and missing.json()["error"]["code"] == "csrf_failed"
    wrong = await client.post("/api/v1/conversations", json={"title": "x"}, headers={"X-CSRF-Token": "nope"}, csrf=False)
    assert wrong.status_code == 403
    assert (await client.post("/api/v1/conversations", json={"title": "x"})).status_code == 201
    assert (await client.get("/api/v1/conversations")).status_code == 200  # reads need no CSRF token


async def test_remember_me_controls_cookie_persistence(client):
    await register(client)
    session_login = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": STRONG_PASSWORD},
                                      csrf=False)
    remember_login = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": STRONG_PASSWORD,
                                                                   "remember_me": True}, csrf=False)
    refresh_line = lambda r: next(l for l in r.headers.get_list("set-cookie") if l.startswith("refresh_token"))
    assert "max-age" not in refresh_line(session_login).lower()
    assert "max-age=2592000" in refresh_line(remember_login).lower()


async def test_login_rate_limited(settings, db, llm):
    from app.main import create_app
    from tests.conftest import _make_client
    app = create_app(make_settings(rate_limit_enabled=True, rate_limit_login_per_minute=3), db=db, llm=llm)
    async with app.router.lifespan_context(app), await _make_client(app) as c:
        codes = [(await c.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"}, csrf=False)).status_code
                 for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


async def test_profile_and_preferences_update(client):
    await register(client)
    r = await client.patch("/api/v1/users/me", json={"full_name": "Alice B", "preferences": {"theme": "dark", "show_confidence": True}})
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] == "Alice B" and body["preferences"] == {"theme": "dark", "show_confidence": True, "expand_analysis": False,
                                                                           "timezone": "UTC", "sync_reminders_to_calendar": False,
                                                                           "planner_day_start": "09:00", "planner_day_end": "18:00"}
    assert (await client.patch("/api/v1/users/me", json={"preferences": {"theme": "neon"}})).status_code == 422

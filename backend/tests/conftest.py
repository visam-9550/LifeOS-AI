import os
import socket
import sys
import tempfile
import uuid

os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
os.environ["APP_ENV"] = "test"

if sys.platform == "win32":
    # Windows has no socketpair(): Python emulates it with a loopback TCP connection every time an asyncio event loop is created. Test runs create
    # thousands of loops, which fills Windows' ephemeral-port table with TIME_WAIT entries; once it is full, creating ANY event loop hangs. asyncio only
    # needs the pair as an internal wake-up channel, and a connected UDP pair does that job with no handshake and no TIME_WAIT.
    def _udp_socketpair(*_args, **_kwargs):
        a, b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        a.connect(b.getsockname())
        b.connect(a.getsockname())
        return a, b

    socket.socketpair = _udp_socketpair

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.fakes.fake_llm import ScriptedLLM  # noqa: E402
from tests.fakes.fake_mongo import FakeDatabase  # noqa: E402

STRONG_PASSWORD = "Str0ng!Passw0rd"


_STATEMENT_DIR = tempfile.mkdtemp(prefix="lifeos-test-statements-")


def make_settings(**overrides) -> Settings:
    base = dict(google_oauth_client_id="test-client-id", google_oauth_client_secret="test-client-secret", statement_storage_dir=_STATEMENT_DIR, rag_storage_dir=_STATEMENT_DIR + "-docs", embedding_provider="hash", qdrant_path=":memory:", email_attachment_storage_dir=_STATEMENT_DIR + "-mail", secret_key="test-secret-key-that-is-at-least-32-characters", app_env="test", rate_limit_enabled=False,
                tool_retry_backoff_seconds=0.0)
    return Settings(_env_file=None, **{**base, **overrides})


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest_asyncio.fixture
async def db():
    """In-memory fake by default; a real MongoDB when TEST_MONGODB_URL is set (same tests, both backends)."""
    url = os.environ.get("TEST_MONGODB_URL")
    if not url:
        yield FakeDatabase()
        return
    from pymongo import AsyncMongoClient
    from app.core.database import Database
    client = AsyncMongoClient(url, tz_aware=True, serverSelectionTimeoutMS=4000)
    name = f"lifeos_test_{uuid.uuid4().hex[:10]}"
    database = Database(client[name], client)
    await database.ensure_indexes()
    yield database
    await client.drop_database(name)
    await client.close()


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM()


class ApiClient(httpx.AsyncClient):
    """httpx client that mimics the frontend: echoes the csrf_token cookie in X-CSRF-Token.
    Pass csrf=False to omit the header (to test CSRF protection)."""

    async def request(self, method, url, *, csrf=True, **kwargs):
        if csrf and method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            token = self.cookies.get("csrf_token")
            if token:
                kwargs["headers"] = {"X-CSRF-Token": token, **(kwargs.get("headers") or {})}
        return await super().request(method, url, **kwargs)

    async def post(self, url, *, csrf=True, **kw): return await self.request("POST", url, csrf=csrf, **kw)
    async def patch(self, url, *, csrf=True, **kw): return await self.request("PATCH", url, csrf=csrf, **kw)
    async def put(self, url, *, csrf=True, **kw): return await self.request("PUT", url, csrf=csrf, **kw)
    async def delete(self, url, *, csrf=True, **kw): return await self.request("DELETE", url, csrf=csrf, **kw)


async def _make_client(app) -> ApiClient:
    return ApiClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest_asyncio.fixture
async def app(settings, db, llm):
    application = create_app(settings, db=db, llm=llm)
    async with application.router.lifespan_context(application):
        yield application


@pytest_asyncio.fixture
async def client(app):
    async with await _make_client(app) as c:
        yield c


@pytest_asyncio.fixture
async def make_client(app):
    """Factory for additional independent clients (separate cookie jars = separate users)."""
    clients: list[ApiClient] = []

    async def factory() -> ApiClient:
        c = await _make_client(app)
        clients.append(c)
        return c

    yield factory
    for c in clients:
        await c.aclose()


async def register(client: ApiClient, email="alice@example.com", name="Alice Example", password=STRONG_PASSWORD):
    return await client.post("/api/v1/auth/register", json={"full_name": name, "email": email, "password": password,
                                                            "confirm_password": password})


@pytest_asyncio.fixture
async def authed(client):
    response = await register(client)
    assert response.status_code == 201, response.text
    return client


@pytest.fixture
def fake_mail(app):
    """Replaces the Gmail provider with an in-memory fake (same contract). No test ever contacts Google or sends real mail."""
    from tests.fakes.fake_mail import FakeProvider
    fake = FakeProvider()
    app.state.container.mail.registry.register(fake)
    return fake


@pytest.fixture
def tools_env(app):
    """Registers the TEST-ONLY tools into the app's tool registry (production registers none in Phase 1)."""
    from tests.fakes.fake_tools import install_test_tools
    app.state.container.tools.clear()  # isolate the framework tests from the real production tools
    return install_test_tools(app.state.container.tools)

import pytest
from bson import ObjectId

from app.core.errors import InvalidIdentifierError, RateLimitError
from app.middleware.rate_limit import RateLimiter
from app.models.message import Message
from app.services.context_service import select_within_budget
from app.services.title_service import clean_title
from app.utils.ids import parse_object_id
from app.utils.redact import redact
from app.utils.time import utcnow
from app.utils.tokens import estimate_tokens


def _msg(i: int, text: str) -> Message:
    return Message(_id=ObjectId(), conversation_id=ObjectId(), user_id=ObjectId(), role="user" if i % 2 == 0 else "assistant",
                   content=text, created_at=utcnow())


def test_history_window_keeps_most_recent_messages_in_order():
    msgs = [_msg(i, f"m{i}") for i in range(30)]
    picked = select_within_budget(msgs, max_messages=20, token_budget=10_000)
    assert [m.content for m in picked] == [f"m{i}" for i in range(10, 30)]


def test_history_respects_token_budget_but_always_keeps_latest():
    msgs = [_msg(i, "x" * 400) for i in range(10)]  # ~104 tokens each
    picked = select_within_budget(msgs, max_messages=20, token_budget=250)
    assert len(picked) == 2 and picked[-1] is msgs[-1]
    huge = [_msg(0, "y" * 100_000)]
    assert len(select_within_budget(huge, 20, 10)) == 1  # never returns empty context for a non-empty chat


def test_token_estimate_is_monotonic():
    assert estimate_tokens("a" * 400) > estimate_tokens("a" * 40)


def test_rate_limiter_blocks_after_limit_and_scopes_by_key():
    limiter = RateLimiter()
    for _ in range(3):
        limiter.check("k", 3)
    with pytest.raises(RateLimitError) as exc:
        limiter.check("k", 3)
    assert "Retry-After" in exc.value.headers
    limiter.check("other", 3)  # different key unaffected
    RateLimiter(enabled=False).check("k", 0)  # disabled limiter never blocks


def test_object_id_validation():
    assert isinstance(parse_object_id(str(ObjectId())), ObjectId)
    for bad in ("nope", "123", "", "{'$ne': 1}"):
        with pytest.raises(InvalidIdentifierError):
            parse_object_id(bad)


def test_redaction_removes_keys_and_connection_strings():
    text = "bad key sk-proj-ABCDEF1234567890 and mongodb+srv://user:pw@host/db and AIzaSyA1234567890123456789012"
    out = redact(text)
    assert "sk-proj" not in out and "user:pw" not in out and "AIza" not in out


def test_title_cleanup():
    assert clean_title('  "Understanding LangGraph Conditional Edges."  ') == "Understanding LangGraph Conditional Edges"
    assert len(clean_title("word " * 100)) <= 80


def test_tracing_is_off_by_default_and_flags_a_missing_key():
    from app.core.tracing import tracing_status
    assert tracing_status({}).enabled is False
    half = tracing_status({"LANGSMITH_TRACING": "true"})
    assert half.enabled is False and "LANGSMITH_API_KEY" in (half.problem or "")
    on = tracing_status({"LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "k", "LANGSMITH_PROJECT": "lifeos"})
    assert on.enabled and on.project == "lifeos" and on.problem is None


def test_production_requires_a_dedicated_email_key_and_an_https_redirect_when_google_is_configured():
    import pytest
    from pydantic import ValidationError
    from app.core.config import Settings
    base = dict(_env_file=None, secret_key="a" * 40, app_env="production", cookie_secure=True, google_oauth_client_id="id", google_oauth_client_secret="s")
    with pytest.raises(ValidationError, match="EMAIL_ENCRYPTION_KEYS"):
        Settings(**base, google_oauth_redirect_uri="https://app.example.com/cb")
    with pytest.raises(ValidationError, match="https"):
        Settings(**base, email_encryption_keys="k", google_oauth_redirect_uri="http://app.example.com/cb")
    assert Settings(**base, email_encryption_keys="k", google_oauth_redirect_uri="https://app.example.com/cb").google_oauth_client_id == "id"
    assert Settings(_env_file=None, secret_key="a" * 40, app_env="production", cookie_secure=True).google_oauth_client_id is None  # no Google, no requirement

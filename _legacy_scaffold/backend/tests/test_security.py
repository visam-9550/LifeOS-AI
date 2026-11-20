import os

os.environ["SECRET_KEY"] = "test-secret-key-that-is-at-least-32-characters"

from app.core.security import hash_password, verify_password
from app.schemas.assistant import IntentResult


def test_password_hash_is_not_plaintext():
    password = "strong-password-123"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("wrong-password", hashed)


def test_intent_schema_rejects_invalid_confidence():
    try:
        IntentResult(primary_intent="GENERAL", intents=["GENERAL"], target_agents=["general_assistant"],
                     intent_reason="question", confidence=1.2, requires_action=False,
                     requires_clarification=False, execution_summary="done")
    except ValueError:
        return
    raise AssertionError("Invalid confidence should be rejected")

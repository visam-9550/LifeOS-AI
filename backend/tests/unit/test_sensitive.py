import pytest

from app.services.memory_service import content_key
from app.utils.sensitive import sensitive_reason


@pytest.mark.parametrize("text,label", [
    ("my password is hunter2", "credential"),
    ("The wifi passcode: 12345678", "credential"),
    ("remember my API key = abcd1234efgh", "credential"),
    ("my card is 4111 1111 1111 1111", "payment card"),
    ("card 5500-0000-0000-0004 expires soon", "payment card"),
    ("ssn 123-45-6789", "government id"),
    ("my aadhaar is 2345 6789 0123", "government id"),
    ("-----BEGIN RSA PRIVATE KEY----- MIIE", "private key"),
    ("use sk-proj-abcdefghijklmnop for openai", "credential"),
    ("db is mongodb+srv://user:pw@cluster.example.net/app", "credential"),
    ("my IBAN: GB82WEST12345698765432", "bank account"),
])
def test_sensitive_content_is_detected(text, label):
    assert sensitive_reason(text) == label


@pytest.mark.parametrize("text", [
    "I prefer learning Python in the morning",
    "My favourite number is 42 and my phone is 98765 43210",
    "I weigh 70 kg and run 5 km on Sundays",
    "My sister Priya's birthday is on 12 March",
    "Order number 1234567 arrives on Friday",  # 7 digits: not a card
])
def test_ordinary_personal_facts_are_allowed(text):
    assert sensitive_reason(text) is None


def test_the_reason_never_contains_the_secret():
    assert "hunter2" not in (sensitive_reason("my password is hunter2") or "")


def test_content_key_ignores_case_punctuation_and_spacing():
    assert content_key("I  prefer Python, in the MORNING!") == content_key("i prefer python in the morning")

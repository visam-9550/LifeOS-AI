"""Detect content that must never be stored as long-term memory (credentials, payment cards, government ids).

Returns only a category label, never the matched text, so a rejection cannot leak what it rejected.
"""
import re

from app.utils.redact import redact

_FIRST: list[tuple[str, re.Pattern[str]]] = [
    ("credential", re.compile(r"(?i)\b(password|passcode|passwd|pin|cvv|cvc|otp|secret|api[ _-]?key|token)\b\s*(is|was|=|:)\s*\S+")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
_LAST: list[tuple[str, re.Pattern[str]]] = [
    ("government id", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),  # US SSN
    ("government id", re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b(?!\s?\d)")),  # 12-digit national id (e.g. Aadhaar)
    ("bank account", re.compile(r"(?i)\b(iban|account\s*(number|no\.?))\b\s*(is|=|:)?\s*[A-Z0-9][A-Z0-9 -]{7,}")),
]
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total, flip = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if flip:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
        flip = not flip
    return total % 10 == 0


def sensitive_reason(text: str) -> str | None:
    """A short category such as 'credential' or 'payment card', or None when the text looks safe to store."""
    for label, pattern in _FIRST:
        if pattern.search(text):
            return label
    for match in _CARD.finditer(text):  # before national ids: a valid card number must be labelled as a card
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return "payment card"
    for label, pattern in _LAST:
        if pattern.search(text):
            return label
    if redact(text) != text:  # API keys, bearer tokens, connection strings
        return "credential"
    return None

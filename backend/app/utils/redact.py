"""Scrub secrets from text before it is stored or logged (provider errors sometimes echo keys)."""
import re

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),         # OpenAI-style keys
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),       # Google API keys
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"mongodb(?:\+srv)?://[^\s]+"),    # connection strings with credentials
]


def redact(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text

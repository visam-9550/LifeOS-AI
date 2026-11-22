"""Gmail search-query construction from VALIDATED fields.

The model never writes a Gmail query. It supplies structured fields; this module turns them into operators, and any text that could
smuggle in an operator of its own (`in:`, `label:`, `-`, parentheses, quotes) is neutralised first.
"""
import re

from app.mail.providers.base import SearchQuery

_SAFE_WORD = re.compile(r"[^\w@.+\-]", re.UNICODE)


def _words(text: str) -> list[str]:
    out = []
    for raw in text.split():
        if ":" in raw:  # looks like an operator ("in:anywhere", "from:x"): never passed through
            raw = raw.split(":", 1)[1]
        word = _SAFE_WORD.sub("", raw).lstrip("-")
        if word:
            out.append(word)
    return out[:10]


def _value(text: str) -> str:
    cleaned = " ".join(_words(text))
    return f'"{cleaned}"' if " " in cleaned else cleaned


def _gmail_date(iso: str) -> str:
    return iso.replace("-", "/")


def build_gmail_query(q: SearchQuery) -> str:
    parts: list[str] = []
    folder = {"inbox": "in:inbox", "sent": "in:sent", "drafts": "in:drafts"}.get(q.folder)
    if folder:
        parts.append(folder)
    for op, value in (("from", q.sender), ("to", q.recipient), ("subject", q.subject)):
        if value and (v := _value(value)):
            parts.append(f"{op}:{v}")
    if q.text:
        parts.extend(_words(q.text))
    if q.after:
        parts.append(f"after:{_gmail_date(q.after)}")
    if q.before:
        parts.append(f"before:{_gmail_date(q.before)}")
    if q.unread:
        parts.append("is:unread")
    if q.starred:
        parts.append("is:starred")
    if q.has_attachment:
        parts.append("has:attachment")
    return " ".join(parts)

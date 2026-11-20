"""Resolving a user's reference ("the project task", or an id) to exactly one of their records."""
import re
from collections.abc import Callable
from typing import TypeVar

from app.core.errors import AmbiguousReferenceError, RecordNotFoundError

T = TypeVar("T")
_OBJECT_ID = re.compile(r"^[0-9a-fA-F]{24}$")


def is_object_id(value: str) -> bool:
    return bool(_OBJECT_ID.match(value.strip()))


def contains_pattern(text: str) -> dict:
    """Case-insensitive, regex-escaped 'contains' filter (user text is never used as a raw pattern)."""
    return {"$regex": re.escape(text.strip()), "$options": "i"}


def choose_one(matches: list[T], ref: str, label: str, title_of: Callable[[T], str]) -> T:
    """Exactly one match, or a typed, user-facing error. Never guesses between several candidates."""
    if not matches:
        raise RecordNotFoundError(f"I couldn't find a {label} matching '{ref.strip()[:60]}'.")
    if len(matches) == 1:
        return matches[0]
    exact = [m for m in matches if title_of(m).strip().lower() == ref.strip().lower()]
    if len(exact) == 1:
        return exact[0]
    names = ", ".join(f"'{title_of(m)[:40]}'" for m in matches[:5])
    raise AmbiguousReferenceError(f"More than one {label} matches '{ref.strip()[:60]}': {names}. Which one do you mean?")

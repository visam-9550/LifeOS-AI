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


def split_choice(ref: str) -> tuple[str, str | None]:
    """'buy groceries (due Sun 29 Nov)' -> ('buy groceries', 'due Sun 29 Nov'): the form in which choices are offered back to the user."""
    m = re.match(r"^\s*(.+?)\s*\(([^()]{2,80})\)\s*$", ref)
    return (m.group(1), m.group(2)) if m else (ref, None)


def choose_one(matches: list[T], ref: str, label: str, title_of: Callable[[T], str], detail_of: Callable[[T], str] | None = None) -> T:
    """Exactly one match, or a typed, user-facing error listing the candidates (with what tells them apart, e.g. a due date).

    Several candidates that look exactly the same (same title and same detail) are duplicates, not a choice the user could make: the first is used."""
    if not matches:
        raise RecordNotFoundError(f"I couldn't find a {label} matching '{ref.strip()[:60]}'.")
    if len(matches) == 1:
        return matches[0]
    exact = [m for m in matches if title_of(m).strip().lower() == ref.strip().lower()]
    if len(exact) == 1:
        return exact[0]
    candidates = exact or matches

    def shown(m: T) -> str:
        detail = detail_of(m) if detail_of else ""
        return f"{title_of(m)[:60]} ({detail})" if detail else title_of(m)[:60]
    if len({shown(m).strip().lower() for m in candidates}) == 1:
        return candidates[0]
    options = list(dict.fromkeys(shown(m) for m in candidates))[:6]
    names = ", ".join(f"'{o}'" for o in options)
    raise AmbiguousReferenceError(f"More than one {label} matches '{ref.strip()[:60]}': {names}. Which one do you mean?",
                                  details=[{"option": o} for o in options])

"""Tolerant types for LLM-drafted content.

Models routinely send `{}` or null for an empty list, a lone string for a one-item list, or text slightly over a limit. None of that
should fail a whole request, so drafts use these types and the SERVICE then validates what actually matters (counts, ids, keys).
"""
from typing import Annotated, Any, TypeVar

from pydantic import BeforeValidator

from app.learning.safety import clip

T = TypeVar("T")


def S(limit: int) -> Any:
    """Text that is trimmed and cut to `limit` instead of rejected."""
    return Annotated[str, BeforeValidator(lambda v: clip(v, limit))]


def _to_list(value: Any) -> Any:
    if value is None or value == {} or value == "":
        return []
    if isinstance(value, (str, dict)):
        return [value]
    return value


def LList(item: Any) -> Any:  # noqa: N802  (a type factory, named like the typing helpers)
    return Annotated[list[item], BeforeValidator(_to_list)]


def level_word(value: Any, default: str = "beginner") -> str:
    v = str(value or "").strip().lower()
    return v if v in ("beginner", "intermediate", "advanced") else default

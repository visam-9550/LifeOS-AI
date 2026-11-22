"""LangSmith tracing status. Tracing is OFF unless the operator sets the standard LangSmith environment variables.

No tracing code runs here: langchain-core reads `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` itself. This module only
reports the state at startup so it is never a surprise. Traces include prompts, which contain the user's financial data, so enabling
tracing sends that data to a third party; see docs/module3-security.md before turning it on outside development.
"""
import os
from contextlib import contextmanager
from dataclasses import dataclass

_TRUE = {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class TracingStatus:
    enabled: bool
    project: str | None
    problem: str | None


def tracing_status(env: dict[str, str] | None = None) -> TracingStatus:
    e = os.environ if env is None else env
    flag = (e.get("LANGSMITH_TRACING") or e.get("LANGCHAIN_TRACING_V2") or "").strip().lower() in _TRUE
    if not flag:
        return TracingStatus(False, None, None)
    key = e.get("LANGSMITH_API_KEY") or e.get("LANGCHAIN_API_KEY")
    project = e.get("LANGSMITH_PROJECT") or e.get("LANGCHAIN_PROJECT")
    if not key:
        return TracingStatus(False, project, "Tracing is switched on but no LANGSMITH_API_KEY is set: traces will fail to upload.")
    return TracingStatus(True, project or "default", None)


@contextmanager
def private_trace():
    """Switch tracing OFF for the calls inside the block. Used around every LLM call that sees email content: traces would otherwise
    carry message bodies and addresses to a third party. A no-op when tracing is not on or the library is unavailable."""
    try:
        from langsmith import tracing_context
    except Exception:  # pragma: no cover
        yield
        return
    with tracing_context(enabled=False):
        yield

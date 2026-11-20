"""State carried through the assistant LangGraph workflow."""
from datetime import datetime
from typing import Any, TypedDict

from app.agents.supervisor.intent_classifier import ContextMessage
from app.schemas.intent import IntentResult


class AssistantState(TypedDict, total=False):
    # inputs (set by AssistantService before the run)
    user_id: str
    conversation_id: str
    user_message_id: str
    user_message: str
    started_at: float
    # loaded context
    user_context: dict[str, Any]
    history: list[ContextMessage]
    summary: str | None
    # classification / routing
    intent: IntentResult
    route: str  # "general" | "handoff"
    execution_status: str  # completed | handoff_prepared | clarification_needed
    handoff: list[dict[str, Any]]
    # output
    response: str
    assistant_message_id: str
    assistant_created_at: datetime

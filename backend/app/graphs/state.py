"""State carried through the assistant LangGraph workflow."""
from datetime import datetime
from typing import Any, TypedDict

from app.agents.supervisor.intent_classifier import ContextMessage
from app.schemas.execution import ExecutionPlan
from app.schemas.intent import IntentResult


class AssistantState(TypedDict, total=False):
    answer_directly: bool  # planning found no action for a question: answer it conversationally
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
    execution_status: str  # completed | handoff_prepared | clarification_needed | awaiting_confirmation | executed | ...
    handoff: list[dict[str, Any]]
    # Module 2 execution (ids/plain data only: nodes reload records through ExecutionService)
    plan: ExecutionPlan
    execution_id: str
    execution_state: str
    verdict: dict[str, Any]
    execution_summary: dict[str, Any]
    # output
    response: str
    follow_up: dict[str, Any] | None  # questions still needed + suggested next steps (FollowUp as JSON)
    assistant_message_id: str
    assistant_created_at: datetime

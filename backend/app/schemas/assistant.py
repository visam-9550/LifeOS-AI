from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.execution import ExecutionOut
from app.schemas.intent import AgentName, ExtractedEntity, Intent

ExecutionStatus = Literal["completed", "handoff_prepared", "clarification_needed", "awaiting_confirmation", "executed",
                          "partially_executed", "execution_failed", "execution_cancelled", "execution_pending"]


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    content: str = Field(min_length=1, max_length=8000)
    # Client-generated idempotency key; a retry with the same key never duplicates the user message.
    client_request_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be empty")
        return value


class ClassifyRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be empty")
        return value


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str  # assistant message id
    user_message_id: str
    response: str
    primary_intent: Intent
    intents: list[Intent]
    target_agents: list[AgentName]
    intent_reason: str
    confidence: float  # model-estimated signal, not a calibrated probability
    requires_action: bool = False
    requires_clarification: bool
    clarification_question: str | None = None
    extracted_entities: list[ExtractedEntity] = []
    execution_status: ExecutionStatus
    execution: ExecutionOut | None = None  # Module 2: present when a specialist execution was planned
    created_at: datetime


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    llm_configured: bool
    llm_provider: str

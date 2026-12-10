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


class FollowUpQuestion(BaseModel):
    """Something the assistant needs (required) or would like (optional) to know. `options` are ready-made answers the user can pick."""
    question: str = Field(max_length=300)
    field: str | None = Field(default=None, max_length=60)
    required: bool = True
    options: list[str] = Field(default_factory=list, max_length=8)


class FollowUpLink(BaseModel):
    label: str = Field(max_length=60)
    href: str = Field(max_length=200, pattern=r"^/[A-Za-z0-9/_\-?=&.]*$")  # same-site paths only


class FollowUp(BaseModel):
    """What comes after a reply: questions that must be answered before the request can be completed, and a few next steps the user can
    send with one click. `lead` is the short sentence shown above the questions (the full reply text also lists them, for the history)."""
    lead: str | None = Field(default=None, max_length=300)
    questions: list[FollowUpQuestion] = Field(default_factory=list, max_length=6)
    suggestions: list[str] = Field(default_factory=list, max_length=4)
    links: list[FollowUpLink] = Field(default_factory=list, max_length=3)

    def empty(self) -> bool:
        return not (self.questions or self.suggestions or self.links)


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
    follow_up: FollowUp | None = None  # questions still needed + suggested next steps
    created_at: datetime


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    llm_configured: bool
    llm_provider: str

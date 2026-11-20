from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Intent(StrEnum):
    GENERAL = "GENERAL"
    PLANNER = "PLANNER"
    FINANCE = "FINANCE"
    LEARNING = "LEARNING"
    EMAIL = "EMAIL"
    CALENDAR = "CALENDAR"
    MEMORY = "MEMORY"
    RESEARCH = "RESEARCH"
    SHOPPING = "SHOPPING"


class Agent(StrEnum):
    GENERAL = "general_assistant"
    PLANNER = "planner_agent"
    FINANCE = "finance_agent"
    LEARNING = "learning_agent"
    EMAIL = "email_agent"
    CALENDAR = "calendar_agent"
    MEMORY = "memory_agent"
    RESEARCH = "research_agent"
    SHOPPING = "shopping_agent"


class IntentResult(BaseModel):
    primary_intent: Intent
    intents: list[Intent] = Field(min_length=1)
    target_agents: list[Agent] = Field(min_length=1)
    intent_reason: str = Field(min_length=1, max_length=1000)
    confidence: float = Field(ge=0, le=1)
    requires_action: bool
    requires_clarification: bool
    clarification_question: str | None = None
    extracted_entities: dict[str, Any] = Field(default_factory=dict)
    execution_summary: str


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    content: str = Field(min_length=1, max_length=10000)


class AssistantResponse(IntentResult):
    conversation_id: str
    message_id: str
    response: str
    execution_status: str
    created_at: datetime


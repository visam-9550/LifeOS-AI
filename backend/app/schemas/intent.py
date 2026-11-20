"""Intent taxonomy and the structured classification result.

To add a specialist agent later: add an `Intent`, an `AgentName`, an entry in `INTENT_TO_AGENT`
and a registry entry in `app.agents.registry`. Nothing else in the workflow needs to change.
"""
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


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


class AgentName(StrEnum):
    GENERAL = "general_assistant"
    PLANNER = "planner_agent"
    FINANCE = "finance_agent"
    LEARNING = "learning_agent"
    EMAIL = "email_agent"
    CALENDAR = "calendar_agent"
    MEMORY = "memory_agent"
    RESEARCH = "research_agent"
    SHOPPING = "shopping_agent"


INTENT_TO_AGENT: dict[Intent, AgentName] = {
    Intent.GENERAL: AgentName.GENERAL,
    Intent.PLANNER: AgentName.PLANNER,
    Intent.FINANCE: AgentName.FINANCE,
    Intent.LEARNING: AgentName.LEARNING,
    Intent.EMAIL: AgentName.EMAIL,
    Intent.CALENDAR: AgentName.CALENDAR,
    Intent.MEMORY: AgentName.MEMORY,
    Intent.RESEARCH: AgentName.RESEARCH,
    Intent.SHOPPING: AgentName.SHOPPING,
}


class ExtractedEntity(BaseModel):
    """A fact explicitly present in the user's message (amount, date, topic, ...)."""
    name: str = Field(max_length=60, description="Entity type, e.g. amount, category, topic, duration, date")
    value: str = Field(max_length=300, description="Value exactly as stated by the user")


class IntentResult(BaseModel):
    """Structured output of the intent classifier.

    `confidence` is a model-estimated signal, NOT a calibrated probability.
    `intent_reason` must cite observable message details, never hidden reasoning.
    """
    primary_intent: Intent
    intents: list[Intent] = Field(min_length=1, description="All applicable intents, primary first")
    target_agents: list[AgentName] = Field(min_length=1)
    intent_reason: str = Field(min_length=1, max_length=600)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_action: bool = Field(default=False, description="True if the user asks to perform/record something, not just to be informed")
    requires_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)
    extracted_entities: list[ExtractedEntity] = Field(default_factory=list, max_length=20)
    execution_summary: str = Field(default="", max_length=500, description="One sentence: what would be done for the user (empty if unclear)")

    @field_validator("intent_reason", "execution_summary", "clarification_question", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _normalize(self) -> "IntentResult":
        # Primary must be part of the list and the list must be unique and ordered primary-first.
        ordered = [self.primary_intent] + [i for i in self.intents if i != self.primary_intent]
        self.intents = list(dict.fromkeys(ordered))
        return self

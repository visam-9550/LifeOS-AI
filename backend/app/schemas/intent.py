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


def _clip(limit: int):
    """Over-long free text from the model is shortened, not rejected: a verbose reason must not fail the whole request."""
    def clip(value):
        return value.strip()[:limit] if isinstance(value, str) else value
    return clip


class ExtractedEntity(BaseModel):
    """A fact explicitly present in the user's message (amount, date, topic, ...)."""
    name: str = Field(max_length=60, description="Entity type, e.g. amount, category, topic, duration, date")
    value: str = Field(max_length=300, description="Value exactly as stated by the user")

    @field_validator("name", mode="before")
    @classmethod
    def _clip_name(cls, value):
        return _clip(60)(value)

    @field_validator("value", mode="before")
    @classmethod
    def _clip_value(cls, value):
        return _clip(300)(value if isinstance(value, str) else str(value))


class IntentResult(BaseModel):
    """Structured output of the intent classifier.

    `confidence` is a model-estimated signal, NOT a calibrated probability.
    `intent_reason` must cite observable message details, never hidden reasoning.
    """
    primary_intent: Intent
    intents: list[Intent] = Field(min_length=1, description="All applicable intents, primary first")
    target_agents: list[AgentName] = Field(default_factory=list, description="Ignored: always derived from `intents`")
    intent_reason: str = Field(min_length=1, max_length=600)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_action: bool = Field(default=False, description="True if the user asks to perform/record something, not just to be informed")
    requires_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)
    extracted_entities: list[ExtractedEntity] = Field(default_factory=list, max_length=20)
    execution_summary: str = Field(default="", max_length=500, description="One sentence: what would be done for the user (empty if unclear)")

    @field_validator("intent_reason", mode="before")
    @classmethod
    def _clip_reason(cls, value):
        return _clip(600)(value)

    @field_validator("execution_summary", mode="before")
    @classmethod
    def _clip_summary(cls, value):
        return _clip(500)(value)

    @field_validator("clarification_question", mode="before")
    @classmethod
    def _clip_question(cls, value):
        return _clip(500)(value)

    @field_validator("target_agents", mode="before")
    @classmethod
    def _ignore_model_agents(cls, value):
        return []  # the model never chooses agents; see _normalize

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        if 2 <= value <= 100:  # a percentage such as 85 (1.2 is just slightly over 1: clamped below)
            value = value / 100
        return min(1.0, max(0.0, float(value)))

    @field_validator("extracted_entities", mode="before")
    @classmethod
    def _cap_entities(cls, value):
        # Models often send {} when there are none, or {"amount": "250"} instead of a list of name/value pairs.
        if value is None:
            return []
        if isinstance(value, dict):
            value = [{"name": str(k), "value": v if isinstance(v, str) else str(v)} for k, v in value.items() if v not in (None, "")]
        return value[:20] if isinstance(value, list) else value

    @model_validator(mode="after")
    def _normalize(self) -> "IntentResult":
        # Primary must be part of the list and the list must be unique and ordered primary-first.
        ordered = [self.primary_intent] + [i for i in self.intents if i != self.primary_intent]
        self.intents = list(dict.fromkeys(ordered))
        self.target_agents = [INTENT_TO_AGENT[i] for i in self.intents]
        return self

"""Registry of specialist agents.

Module 1 only prepares hand-off metadata. When a specialist agent is implemented, register its
executor here and flip `available`; the supervisor graph needs no other change.
"""
from dataclasses import dataclass

from app.schemas.intent import INTENT_TO_AGENT, AgentName, Intent

_DISPLAY = {
    Intent.GENERAL: "General Assistant", Intent.PLANNER: "Planner Agent", Intent.FINANCE: "Finance Agent",
    Intent.LEARNING: "Learning Agent", Intent.EMAIL: "Email Agent", Intent.CALENDAR: "Calendar Agent",
    Intent.MEMORY: "Memory Agent", Intent.RESEARCH: "Research Agent", Intent.SHOPPING: "Shopping Agent",
}


@dataclass(frozen=True)
class AgentSpec:
    name: AgentName
    intent: Intent
    display_name: str
    available: bool  # True once the specialist is implemented and can be executed


AGENT_REGISTRY: dict[Intent, AgentSpec] = {
    intent: AgentSpec(name=INTENT_TO_AGENT[intent], intent=intent, display_name=_DISPLAY[intent],
                      available=intent is Intent.GENERAL)
    for intent in Intent
}

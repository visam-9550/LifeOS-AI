"""Deterministic routing of a validated IntentResult: general answer vs. specialist hand-off."""
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, Literal

from app.agents.registry import AGENT_REGISTRY
from app.schemas.intent import Intent, IntentResult

Route = Literal["general", "handoff"]


@dataclass(frozen=True)
class RoutingDecision:
    route: Route
    execution_status: Literal["completed", "handoff_prepared"]


def decide_route(intent: IntentResult) -> RoutingDecision:
    specialists = [i for i in intent.intents if i is not Intent.GENERAL]
    if specialists:
        return RoutingDecision("handoff", "handoff_prepared")
    return RoutingDecision("general", "completed")


def build_handoffs(intent: IntentResult, is_executable: Callable[[Intent], bool] | None = None) -> list[dict[str, Any]]:
    """Hand-off metadata for specialist agents. Nothing is executed here.

    `available` is the LIVE answer (`AgentRegistry.is_executable`) when a resolver is given, so a specialist that really
    runs (e.g. finance) is not reported as unavailable; without one it falls back to the static Module 1 flag.
    """
    entities = [e.model_dump() for e in intent.extracted_entities]
    live = is_executable or (lambda i: AGENT_REGISTRY[i].available)
    return [{"agent": AGENT_REGISTRY[i].name.value, "intent": i.value, "available": bool(live(i)),
             "summary": intent.execution_summary, "entities": entities, "requires_action": intent.requires_action}
            for i in intent.intents if i is not Intent.GENERAL]

"""Conditional-edge functions for the assistant graph (pure; no I/O)."""
from app.graphs.state import AssistantState


def after_clarification_check(state: AssistantState) -> str:
    return "clarification" if state["intent"].requires_clarification else "route_request"


def after_route_request(state: AssistantState) -> str:
    return "agent_handoff" if state["route"] == "handoff" else "general_path"

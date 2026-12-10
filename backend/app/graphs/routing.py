"""Conditional-edge functions for the assistant graph (pure; no I/O)."""
from collections.abc import Callable

from app.graphs.state import AssistantState
from app.schemas.execution import ExecutionState
from app.schemas.intent import IntentResult


def after_clarification_check(state: AssistantState) -> str:
    return "clarification" if state["intent"].requires_clarification else "route_request"


def after_route_request(state: AssistantState) -> str:
    return "agent_handoff" if state["route"] == "handoff" else "general_path"


def make_after_route_request(is_executable: Callable[[IntentResult], bool]) -> Callable[[AssistantState], str]:
    """Hand-off requests go to the execution pipeline only when at least one requested specialist is executable.
    Otherwise the unchanged Module 1 hand-off path runs, so nothing regresses while agents are not yet connected."""
    def route(state: AssistantState) -> str:
        if state["route"] != "handoff":
            return "general_path"
        return "build_plan" if is_executable(state["intent"]) else "agent_handoff"
    return route


def after_build_plan(state: AssistantState) -> str:
    if state.get("answer_directly"):
        return "general_path"
    return "validate_plan" if "plan" in state and "execution_id" not in state else "compose_execution_response"


def after_validate_plan(state: AssistantState) -> str:
    """Also the resume point for a retried request whose execution already exists."""
    return {ExecutionState.PLANNING.value: "authorize_plan",
            ExecutionState.AWAITING_CONFIRMATION.value: "request_confirmation",
            ExecutionState.AUTHORIZED.value: "execute_plan"}.get(state.get("execution_state", ""),
                                                                   "compose_execution_response")


def after_authorize_plan(state: AssistantState) -> str:
    return {ExecutionState.AWAITING_CONFIRMATION.value: "request_confirmation",
            ExecutionState.AUTHORIZED.value: "execute_plan"}.get(state.get("execution_state", ""),
                                                                  "compose_execution_response")

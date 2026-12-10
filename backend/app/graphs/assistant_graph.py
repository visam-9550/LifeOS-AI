r"""Assembly of the assistant workflow.

START -> load_user_context -> load_history -> classify_intent -> validate_intent -> check_clarification
   check_clarification --(needs clarification)--> generate_clarification --------------------> save_response
   check_clarification --(otherwise)------------> route_request --general--> general_path --\
                                                              \--handoff--> agent_handoff ---> generate_response -> save_response -> END

Module 2 (only when a requested specialist is executable; otherwise the hand-off path above is unchanged):
   route_request --handoff--> build_plan -> validate_plan -> authorize_plan --(needs approval)--> request_confirmation --\
                                                                       \--(authorized)--> execute_plan -> verify_results -> persist_execution
   every branch (and every planning/authorization failure) ends in compose_execution_response -> save_response -> END
"""
import functools
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graphs.execution_nodes import ExecutionNodes
from app.graphs.nodes import AssistantNodes
from app.graphs.routing import (after_authorize_plan, after_build_plan, after_clarification_check, after_route_request,
                                after_validate_plan, make_after_route_request)
from app.graphs.state import AssistantState
from app.schemas.intent import IntentResult

NodeFn = Callable[[AssistantState], Awaitable[dict[str, Any]]]


def _tracked(name: str, fn: NodeFn) -> NodeFn:
    """Tag any exception with the failing node so failures can be recorded precisely."""
    @functools.wraps(fn)
    async def wrapper(state: AssistantState) -> dict[str, Any]:
        try:
            return await fn(state)
        except Exception as exc:
            if not hasattr(exc, "failed_node"):
                exc.failed_node = name  # type: ignore[attr-defined]
            raise
    return wrapper


async def _check_clarification(state: AssistantState) -> dict[str, Any]:
    return {}  # decision lives in the conditional edge; node exists to make the step explicit


def build_assistant_graph(nodes: AssistantNodes, execution: ExecutionNodes | None = None,
                          is_executable: Callable[[IntentResult], bool] | None = None):
    graph = StateGraph(AssistantState)
    for name, fn in [
        ("load_user_context", nodes.load_user_context), ("load_history", nodes.load_history),
        ("classify_intent", nodes.classify_intent), ("validate_intent", nodes.validate_intent),
        ("check_clarification", _check_clarification), ("generate_clarification", nodes.generate_clarification),
        ("route_request", nodes.route_request), ("general_path", nodes.general_path),
        ("agent_handoff", nodes.agent_handoff), ("generate_response", nodes.generate_response),
        ("save_response", nodes.save_response),
    ]:
        graph.add_node(name, _tracked(name, fn))

    graph.add_edge(START, "load_user_context")
    graph.add_edge("load_user_context", "load_history")
    graph.add_edge("load_history", "classify_intent")
    graph.add_edge("classify_intent", "validate_intent")
    graph.add_edge("validate_intent", "check_clarification")
    graph.add_conditional_edges("check_clarification", after_clarification_check,
                                {"clarification": "generate_clarification", "route_request": "route_request"})
    if execution is None:
        graph.add_conditional_edges("route_request", after_route_request,
                                    {"general_path": "general_path", "agent_handoff": "agent_handoff"})
    else:
        _add_execution_pipeline(graph, execution, is_executable or (lambda _: False))
    graph.add_edge("general_path", "generate_response")
    graph.add_edge("agent_handoff", "generate_response")
    graph.add_edge("generate_response", "save_response")
    graph.add_edge("generate_clarification", "save_response")
    graph.add_edge("save_response", END)
    return graph.compile()


def _add_execution_pipeline(graph: StateGraph, execution: ExecutionNodes, is_executable: Callable[[IntentResult], bool]) -> None:
    for name, fn in [
        ("build_plan", execution.build_plan), ("validate_plan", execution.validate_plan),
        ("authorize_plan", execution.authorize_plan), ("request_confirmation", execution.request_confirmation),
        ("execute_plan", execution.execute_plan), ("verify_results", execution.verify_results),
        ("persist_execution", execution.persist_execution),
        ("compose_execution_response", execution.compose_execution_response),
    ]:
        graph.add_node(name, _tracked(name, fn))
    graph.add_conditional_edges("route_request", make_after_route_request(is_executable),
                                {"general_path": "general_path", "agent_handoff": "agent_handoff",
                                 "build_plan": "build_plan"})
    graph.add_conditional_edges("build_plan", after_build_plan,
                                {"validate_plan": "validate_plan", "general_path": "general_path",
                                 "compose_execution_response": "compose_execution_response"})
    resume_targets = {"authorize_plan": "authorize_plan", "request_confirmation": "request_confirmation",
                      "execute_plan": "execute_plan", "compose_execution_response": "compose_execution_response"}
    graph.add_conditional_edges("validate_plan", after_validate_plan, resume_targets)
    graph.add_conditional_edges("authorize_plan", after_authorize_plan,
                                {"request_confirmation": "request_confirmation", "execute_plan": "execute_plan",
                                 "compose_execution_response": "compose_execution_response"})
    graph.add_edge("request_confirmation", "compose_execution_response")
    graph.add_edge("execute_plan", "verify_results")
    graph.add_edge("verify_results", "persist_execution")
    graph.add_edge("persist_execution", "compose_execution_response")
    graph.add_edge("compose_execution_response", "save_response")

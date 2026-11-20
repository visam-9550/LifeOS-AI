r"""Assembly of the assistant workflow.

START -> load_user_context -> load_history -> classify_intent -> validate_intent -> check_clarification
   check_clarification --(needs clarification)--> generate_clarification --------------------> save_response
   check_clarification --(otherwise)------------> route_request --general--> general_path --\
                                                              \--handoff--> agent_handoff ---> generate_response -> save_response -> END
"""
import functools
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graphs.nodes import AssistantNodes
from app.graphs.routing import after_clarification_check, after_route_request
from app.graphs.state import AssistantState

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


def build_assistant_graph(nodes: AssistantNodes):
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
    graph.add_conditional_edges("route_request", after_route_request,
                                {"general_path": "general_path", "agent_handoff": "agent_handoff"})
    graph.add_edge("general_path", "generate_response")
    graph.add_edge("agent_handoff", "generate_response")
    graph.add_edge("generate_response", "save_response")
    graph.add_edge("generate_clarification", "save_response")
    graph.add_edge("save_response", END)
    return graph.compile()

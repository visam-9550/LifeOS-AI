"""Tools: deterministic business operations behind a validated, permissioned executor.

`register_default_tools` is where each phase adds its real tools (Phase 2: planner, finance, learning, memory).
Phase 1 deliberately registers none: no specialist is executable yet, so Module 1 hand-off behaviour is unchanged.
"""
from app.tools.registry import ToolRegistry


def register_default_tools(registry: ToolRegistry) -> None:
    return None

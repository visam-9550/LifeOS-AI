"""Shared specialist-agent interface.

An agent does not run its own orchestration loop: the shared framework plans, authorizes, executes and persists.
An agent contributes (1) its config, (2) the tools registered for it, and (3) optional deterministic hooks.
"""
from typing import TYPE_CHECKING, Any

from app.schemas.execution import ExecutionStep

if TYPE_CHECKING:  # type-only: the registry package imports this module at runtime
    from app.agents.registry.agent_types import AgentConfig


class SpecialistAgent:
    def __init__(self, config: "AgentConfig") -> None:
        self.config = config

    async def verify(self, step: ExecutionStep, output: dict[str, Any]) -> str | None:
        """Extra, deterministic check of a tool result (e.g. 'the id really exists'). Return an error message to fail
        the step, or None to accept it. The default accepts any output that already passed the tool's output schema."""
        return None

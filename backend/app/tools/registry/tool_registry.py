"""Central tool registry. Only registered tools can run; the LLM can only choose among registered actions."""
from typing import Any

from app.core.errors import ToolNotFoundError, UnsupportedActionError
from app.schemas.intent import Intent
from app.tools.registry.tool_schema import ToolSpec


class ToolRegistry:
    def __init__(self) -> None:
        self._by_name: dict[str, ToolSpec] = {}
        self._by_action: dict[tuple[Intent, str], ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        action = spec.action.upper()
        if spec.name in self._by_name:
            raise ValueError(f"tool '{spec.name}' is already registered")
        if (spec.agent, action) in self._by_action:
            raise ValueError(f"action {spec.agent.value}.{action} is already registered")
        if spec.agent is Intent.GENERAL:
            raise ValueError("the General Assistant uses the response pipeline and has no tools")
        self._by_name[spec.name] = spec
        self._by_action[(spec.agent, action)] = spec

    def clear(self) -> None:
        """Remove every tool. Intended for tests that need an isolated tool set; never called by application code."""
        self._by_name.clear()
        self._by_action.clear()

    def get(self, name: str) -> ToolSpec:
        spec = self._by_name.get(name)
        if spec is None:
            raise ToolNotFoundError()
        return spec

    def get_action(self, agent: Intent, action: str) -> ToolSpec:
        spec = self._by_action.get((agent, action.strip().upper()))
        if spec is None or not spec.enabled:
            raise UnsupportedActionError()
        return spec

    def actions_for(self, agent: Intent) -> list[ToolSpec]:
        return [s for (a, _), s in self._by_action.items() if a is agent and s.enabled]

    def all(self) -> list[ToolSpec]:
        return list(self._by_name.values())

    def catalog(self, agents: set[Intent]) -> list[dict[str, Any]]:
        """Compact, LLM-facing description of approved actions (names + input fields). No handlers, no internals."""
        out = []
        for agent in sorted(agents, key=lambda a: a.value):
            for spec in self.actions_for(agent):
                schema = spec.input_model.model_json_schema()
                required = set(schema.get("required", []))
                fields = [{"name": n, "type": p.get("type") or p.get("format") or "string",
                           "required": n in required, "description": p.get("description", "")}
                          for n, p in schema.get("properties", {}).items()]
                out.append({"agent": agent.value, "action": spec.action.upper(), "description": spec.description,
                            "fields": fields})
        return out

"""Agent registry.

Two views:
  * `AGENT_REGISTRY` - the static Module 1 hand-off table (name/intent/display, `available` only for GENERAL).
  * `AgentRegistry`  - live view used by Module 2: an agent is *executable* only if it is configured, not disabled by
    settings, and has at least one enabled tool registered. The LLM can never introduce an agent: names come from `Intent`.
"""
from app.agents.base import SpecialistAgent
from app.agents.registry.agent_config import AGENT_CONFIGS
from app.agents.registry.agent_types import AgentSpec
from app.core.config import Settings
from app.core.errors import AgentDisabledError, AgentNotFoundError
from app.schemas.intent import INTENT_TO_AGENT, Intent
from app.tools.registry import ToolRegistry

AGENT_REGISTRY: dict[Intent, AgentSpec] = {
    intent: AgentSpec(name=INTENT_TO_AGENT[intent], intent=intent, display_name=AGENT_CONFIGS[intent].display_name,
                      available=intent is Intent.GENERAL)
    for intent in Intent
}


class AgentRegistry:
    def __init__(self, settings: Settings, tools: ToolRegistry) -> None:
        self._settings = settings
        self._tools = tools
        self._agents: dict[Intent, SpecialistAgent] = {i: SpecialistAgent(c) for i, c in AGENT_CONFIGS.items()}

    def register(self, agent: SpecialistAgent) -> None:
        """Replace the default config-driven agent with a specialised implementation (hooks only)."""
        if agent.config.intent not in self._agents:
            raise AgentNotFoundError()
        self._agents[agent.config.intent] = agent

    def is_enabled(self, intent: Intent) -> bool:
        return self._settings.execution_enabled and intent.value not in self._settings.disabled_agent_set

    def is_executable(self, intent: Intent) -> bool:
        return (intent is not Intent.GENERAL and intent in self._agents and self.is_enabled(intent)
                and bool(self._tools.actions_for(intent)))

    def executable_intents(self, intents: list[Intent]) -> list[Intent]:
        return [i for i in intents if self.is_executable(i)]

    def require(self, intent: Intent) -> SpecialistAgent:
        """Return an executable agent or raise a controlled, typed error (never silently reroute)."""
        agent = self._agents.get(intent)
        if agent is None or intent is Intent.GENERAL:
            raise AgentNotFoundError()
        if not self.is_enabled(intent):
            raise AgentDisabledError()
        if not self._tools.actions_for(intent):
            raise AgentNotFoundError("That capability is not available yet.")
        return agent

    def config(self, intent: Intent):
        return AGENT_CONFIGS[intent]

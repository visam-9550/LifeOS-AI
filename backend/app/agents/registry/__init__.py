"""Agent registry package. Re-exports the Module 1 names (`AGENT_REGISTRY`, `AgentSpec`) so existing imports keep working."""
from app.agents.registry.agent_config import AGENT_CONFIGS
from app.agents.registry.agent_registry import AGENT_REGISTRY, AgentRegistry
from app.agents.registry.agent_types import AgentConfig, AgentSpec

__all__ = ["AGENT_CONFIGS", "AGENT_REGISTRY", "AgentConfig", "AgentRegistry", "AgentSpec"]

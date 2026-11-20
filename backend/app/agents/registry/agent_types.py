"""Agent registry value types."""
from dataclasses import dataclass, field

from app.schemas.intent import AgentName, Intent


@dataclass(frozen=True)
class AgentSpec:
    """Module 1 hand-off view of an agent (kept unchanged so intent routing and hand-off metadata keep working)."""
    name: AgentName
    intent: Intent
    display_name: str
    available: bool  # static Module 1 flag; use AgentRegistry.is_executable() for live availability


@dataclass(frozen=True)
class AgentConfig:
    """Declarative definition of a specialist: what it is responsible for and how the planner should treat it."""
    intent: Intent
    display_name: str
    responsibility: str
    instructions: str  # planning guidance given to the LLM (never contains secrets; never shown to the frontend)
    permissions_note: str = ""
    sample_actions: tuple[str, ...] = field(default_factory=tuple)  # documentation of intended actions (Phase 2+)

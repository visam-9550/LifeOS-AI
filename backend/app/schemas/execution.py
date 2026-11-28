"""Execution plans, lifecycle states and API shapes for Module 2 (specialist agent execution).

Three layers of data live here:
  * `PlanDraft`      - what the LLM may propose (strings only; never trusted, never executed directly).
  * `ExecutionPlan`  - the server-validated, canonical plan (typed inputs, server-assigned ids and risk).
  * `ExecutionOut`   - what the API/UI sees (no internals, no secrets).
"""
import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.intent import Intent


class ExecutionState(StrEnum):
    PENDING = "PENDING"
    PLANNING = "PLANNING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


TERMINAL_STATES = frozenset({ExecutionState.PARTIALLY_COMPLETED, ExecutionState.COMPLETED, ExecutionState.FAILED,
                             ExecutionState.CANCELLED, ExecutionState.EXPIRED})

ALLOWED_TRANSITIONS: dict[ExecutionState, frozenset[ExecutionState]] = {
    ExecutionState.PENDING: frozenset({ExecutionState.PLANNING, ExecutionState.FAILED}),
    ExecutionState.PLANNING: frozenset({ExecutionState.AWAITING_CONFIRMATION, ExecutionState.AUTHORIZED, ExecutionState.FAILED,
                                        ExecutionState.CANCELLED}),
    ExecutionState.AWAITING_CONFIRMATION: frozenset({ExecutionState.AUTHORIZED, ExecutionState.CANCELLED,
                                                     ExecutionState.EXPIRED, ExecutionState.FAILED}),
    ExecutionState.AUTHORIZED: frozenset({ExecutionState.RUNNING, ExecutionState.CANCELLED, ExecutionState.FAILED}),
    ExecutionState.RUNNING: frozenset({ExecutionState.COMPLETED, ExecutionState.PARTIALLY_COMPLETED, ExecutionState.FAILED}),
    **{state: frozenset() for state in TERMINAL_STATES},
}


def can_transition(source: ExecutionState, target: ExecutionState) -> bool:
    return target in ALLOWED_TRANSITIONS[source]


class StepState(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class PermissionCategory(StrEnum):
    READ = "A"  # reads: authentication + ownership
    INTERNAL_WRITE = "B"  # reversible internal writes the user explicitly asked for
    CONSEQUENTIAL = "C"  # external / hard-to-reverse: explicit confirmation


# ---------------------------------------------------------------- LLM-proposed draft (untrusted)
class DraftField(BaseModel):
    name: str = Field(max_length=60)
    value: str = Field(max_length=2000)


class DraftStep(BaseModel):
    ref: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_]+$", description="Local label, e.g. s1")
    agent: Intent
    action: str = Field(min_length=1, max_length=64)
    fields: list[DraftField] = Field(default_factory=list, max_length=30,
                                     description="Action inputs as name/value strings, exactly as stated by the user")
    depends_on: list[str] = Field(default_factory=list, max_length=10, description="refs of steps that must succeed first")

    @field_validator("fields", mode="before")
    @classmethod
    def _tolerant_fields(cls, value: Any) -> Any:
        """Models send `fields` as a dict, as one-key dicts, or with numeric values. Accept those shapes; drop what cannot be read
        (a missing input is then asked for by the normal required-input check, never guessed)."""
        if value is None:
            return []
        if isinstance(value, dict):
            value = [{"name": k, "value": v} for k, v in value.items()]
        if not isinstance(value, list):
            return []
        out: list[dict[str, str]] = []
        for item in value:
            if isinstance(item, DraftField):  # built in code, already validated
                out.append(item.model_dump())
                continue
            if not isinstance(item, dict):
                continue
            if len(item) == 1 and next(iter(item)) not in ("name", "value", "field", "key"):
                (key, val), = item.items()
                item = {"name": key, "value": val}
            name = item.get("name") if item.get("name") is not None else item.get("field") or item.get("key")
            val = item.get("value")
            if not isinstance(name, str) or not name.strip() or val is None or isinstance(val, (dict, list)):
                continue
            text = ("true" if val else "false") if isinstance(val, bool) else str(val)
            out.append({"name": name.strip()[:60], "value": text[:2000]})
        return out[:30]


class PlanDraft(BaseModel):
    steps: list[DraftStep] = Field(default_factory=list, max_length=20)
    unsupported_reason: str | None = Field(default=None, max_length=300)


# ---------------------------------------------------------------- validated plan
class ExecutionStep(BaseModel):
    step_id: str
    agent: Intent
    action: str
    tool_name: str
    input: dict[str, Any]
    category: PermissionCategory
    requires_confirmation: bool = False
    depends_on: list[str] = Field(default_factory=list)
    description: str = ""  # server-rendered; shown to the user before confirmation


class ExecutionPlan(BaseModel):
    request_id: str  # the user message this plan answers
    primary_intent: Intent
    steps: list[ExecutionStep]
    explicit_request: bool  # the user asked for an action (not just information)
    requires_confirmation: bool
    unavailable_agents: list[Intent] = Field(default_factory=list)  # requested but not executable: reported, never rerouted
    status: Literal["READY", "REQUIRES_CONFIRMATION"]

    def compute_hash(self, user_id: str) -> str:
        """Binds a confirmation to this user and these exact operations and parameters."""
        canonical = {"user": user_id, "request": self.request_id, "explicit": self.explicit_request,
                     "steps": [{"id": s.step_id, "agent": s.agent.value, "action": s.action, "tool": s.tool_name,
                                "input": s.input, "deps": s.depends_on, "confirm": s.requires_confirmation}
                               for s in self.steps]}
        raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- API shapes
class StepOut(BaseModel):
    step_id: str
    agent: Intent
    action: str
    description: str
    status: StepState
    requires_confirmation: bool = False
    depends_on: list[str] = Field(default_factory=list)
    input: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None  # user-facing result of a succeeded step
    error_code: str | None = None
    error_message: str | None = None


class ExecutionOut(BaseModel):
    id: str
    conversation_id: str
    user_message_id: str
    intent: str
    status: ExecutionState
    requires_confirmation: bool = False
    plan_hash: str | None = None
    confirmation_expires_at: datetime | None = None
    steps: list[StepOut] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ExecutionPage(BaseModel):
    items: list[ExecutionOut]
    total: int
    page: int
    page_size: int
    has_more: bool


class ConfirmRequest(BaseModel):
    """The client must echo the plan hash it was shown; a changed plan can never be approved by an old confirmation."""
    plan_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")

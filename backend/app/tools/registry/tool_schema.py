"""Tool contract: what a tool declares, and what the executor hands it."""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from bson import ObjectId
from pydantic import BaseModel

from app.schemas.execution import PermissionCategory
from app.schemas.intent import Intent

# "read_only": safe to repeat. "key": the tool must dedupe on ctx.idempotency_key. "none": never retried automatically.
Idempotency = Literal["read_only", "key", "none"]


@dataclass(frozen=True)
class ToolContext:
    """Everything a tool may know about the caller. `user_id` comes from the authenticated session, never from LLM output."""
    user_id: ObjectId
    execution_id: ObjectId
    conversation_id: ObjectId
    step_id: str
    idempotency_key: str
    now: datetime
    timezone: str = "UTC"


ToolHandler = Callable[[ToolContext, Any], Awaitable[BaseModel]]


@dataclass(frozen=True)
class ToolSpec:
    name: str  # unique, e.g. "create_task"
    action: str  # approved action name the plan may reference, e.g. "CREATE_TASK" (unique per agent)
    agent: Intent
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: ToolHandler
    category: PermissionCategory
    idempotency: Idempotency = "none"
    timeout_seconds: float | None = None  # None -> settings default
    max_retries: int | None = None  # None -> settings default (only used when idempotency allows retries)
    requires_provider: str | None = None  # e.g. "gmail"; execution fails with provider_not_connected if absent
    enabled: bool = True
    # Optional hooks (pure functions): extra confirmation rule on the validated input, impact text, user-facing result text.
    confirm_if: Callable[[Any], bool] | None = None
    describe: Callable[[Any], str] | None = None
    render: Callable[[Any], str] | None = None
    # Runs on the validated input during planning, BEFORE anything is persisted. Raise an ExecutionError to refuse the
    # input outright (e.g. secrets that must never be stored, not even inside an execution plan).
    screen: Callable[[Any], None] | None = None
    # Runs when the plan is REGISTERED (async, with the real user), BEFORE the plan is hashed for confirmation: resolve the input against current state so
    # the confirmation covers exactly that state (e.g. an email send is bound to the draft's content hash). Receives (user_id, validated input, plan) and returns
    # the new validated input; raise an ExecutionError to refuse the plan.
    bind: Callable[[ObjectId, Any, Any], Awaitable[Any]] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def needs_confirmation(self, validated_input: BaseModel) -> bool:
        if self.category is PermissionCategory.CONSEQUENTIAL:
            return True
        return bool(self.confirm_if and self.confirm_if(validated_input))

    def describe_step(self, validated_input: BaseModel) -> str:
        """User-facing text for the confirmation card. Purely cosmetic, so a faulty hook falls back to the plain description."""
        try:
            return self.describe(validated_input) if self.describe else self.description
        except Exception:
            return self.description

    def render_result(self, output: BaseModel) -> str:
        """Runs after the side effect succeeded, so it must never turn a success into a crash."""
        try:
            return self.render(output) if self.render else "Done."
        except Exception:
            return "Done."

"""MongoDB documents for execution tracking (all user-scoped)."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.base import MongoModel, PyObjectId


class StepRecord(BaseModel):
    step_id: str
    agent: str
    action: str
    tool_name: str
    description: str = ""
    status: str = "PENDING"
    output: dict[str, Any] | None = None
    summary: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    attempts: int = 0
    latency_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ExecutionRecord(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    conversation_id: PyObjectId
    user_message_id: PyObjectId
    plan_id: PyObjectId | None = None
    intent: str
    status: str
    plan: dict[str, Any] | None = None  # snapshot of the validated ExecutionPlan
    plan_hash: str | None = None
    requires_confirmation: bool = False
    step_order: list[str] = Field(default_factory=list)
    steps: dict[str, StepRecord] = Field(default_factory=dict)  # keyed by step_id (dotted-path updates)
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class PendingConfirmation(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    execution_id: PyObjectId
    plan_hash: str
    status: Literal["pending", "confirmed", "cancelled", "expired"]
    expires_at: datetime
    created_at: datetime
    confirmed_at: datetime | None = None


class ToolLog(MongoModel):
    """Tool-level history. Holds a digest of the input, never the raw input (may contain sensitive data)."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    execution_id: PyObjectId
    step_id: str
    tool_name: str
    status: Literal["started", "succeeded", "failed"]
    input_digest: str
    attempts: int = 0
    latency_ms: int | None = None
    output: dict[str, Any] | None = None  # kept so a duplicate call returns the stored result instead of re-running
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None

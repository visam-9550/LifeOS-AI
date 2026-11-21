"""Stored financial insights. Every insight is computed from recorded data; the stored copy lets users dismiss one and
keeps an optional model-written explanation so it is not regenerated (and paid for) on every request."""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId


class Insight(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    key: str  # type:scope:period:currency - unique per user, so regenerating updates instead of duplicating
    type: str
    severity: Literal["info", "notice", "warning"]
    title: str
    summary: str
    period: dict[str, Any]
    currency: str | None = None
    supporting_data: dict[str, Any] = Field(default_factory=dict)
    calculation: str
    limitations: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"]
    data_hash: str  # of the supporting data: when it changes, a stored explanation is stale
    explanation: str | None = None
    explanation_source: Literal["deterministic", "llm"] = "deterministic"
    explain_failed: bool = False  # a model explanation was tried and rejected for this data: do not pay to retry until it changes
    dismissed: bool = False
    created_at: datetime
    updated_at: datetime

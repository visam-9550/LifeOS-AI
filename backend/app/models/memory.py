"""Long-term personal memory. Only explicit, user-requested facts are stored (never whole conversations)."""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId

MemoryCategory = Literal["preference", "fact", "goal", "relationship", "other"]


class Memory(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    content: str
    content_key: str  # normalized form used to detect duplicates
    category: MemoryCategory = "other"
    topic: str | None = None  # normalized subject key, e.g. "learning time"; same topic + different content = conflict
    # Provenance: where this memory came from and how sure we are. Explicit statements are confidence 1.0.
    source: dict[str, Any] = Field(default_factory=dict)
    confidence: float = 1.0
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None  # soft delete; purged by a TTL index on purge_at
    purge_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)

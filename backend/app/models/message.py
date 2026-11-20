from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId


class Message(MongoModel):
    id: PyObjectId = Field(alias="_id")
    conversation_id: PyObjectId
    user_id: PyObjectId
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    intent_reason: str | None = None
    target_agents: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    # User messages: client-generated idempotency key + processing state.
    client_request_id: str | None = None
    status: Literal["pending", "completed", "failed"] | None = None
    # Assistant messages: the user message this answers.
    reply_to: PyObjectId | None = None


class ExecutionFailure(MongoModel):
    """Debug record of a failed assistant run (kept apart from the chat transcript)."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    conversation_id: PyObjectId
    user_message_id: PyObjectId
    error_code: str
    error_type: str
    detail: str
    node: str | None = None
    created_at: datetime

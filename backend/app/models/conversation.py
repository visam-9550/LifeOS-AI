from datetime import datetime
from typing import Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId


class Conversation(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    title: str
    # placeholder -> generated (async LLM title) -> user (manual rename; never overwritten)
    title_source: Literal["placeholder", "generated", "user"] = "placeholder"
    status: Literal["active", "archived"] = "active"
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None = None
    last_message_preview: str | None = None
    # Rolling summary of messages that fell out of the context window (short-term, not long-term memory).
    summary: str | None = None
    summary_up_to: PyObjectId | None = None

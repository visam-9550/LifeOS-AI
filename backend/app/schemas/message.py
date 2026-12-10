from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.models.message import Message


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    intent_reason: str | None = None
    target_agents: list[str] = []
    status: str | None = None
    metadata: dict[str, Any] = {}
    created_at: datetime

    @classmethod
    def from_model(cls, m: Message) -> "MessageResponse":
        # Only whitelisted, user-safe metadata leaves the server (no prompts, no provider details).
        safe_keys = ("intents", "confidence", "requires_clarification", "clarification_question",
                     "execution_status", "requires_action", "extracted_entities", "execution_summary",
                     "execution",  # Module 2: ExecutionOut snapshot (status, steps, user-facing errors only)
                     "follow_up")  # questions still needed + suggested next steps (FollowUp)
        meta = {k: v for k, v in m.metadata.items() if k in safe_keys}
        return cls(id=str(m.id), conversation_id=str(m.conversation_id), role=m.role, content=m.content,
                   intent=m.intent, intent_reason=m.intent_reason, target_agents=m.target_agents,
                   status=m.status, metadata=meta, created_at=m.created_at)


class MessagePage(BaseModel):
    """Chronological (oldest first) page. Pass `next_cursor` as `before` to load older messages."""
    items: list[MessageResponse]
    has_more: bool
    next_cursor: str | None = None

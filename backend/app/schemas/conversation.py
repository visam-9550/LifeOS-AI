from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.conversation import Conversation


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def _non_empty(self) -> "ConversationUpdate":
        if self.title is None and self.status is None:
            raise ValueError("Provide a title or a status to update")
        if self.title is not None:
            self.title = " ".join(self.title.split())
            if not self.title:
                raise ValueError("Title must not be blank")
        return self


class ConversationResponse(BaseModel):
    id: str
    title: str
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None = None
    last_message_preview: str | None = None

    @classmethod
    def from_model(cls, c: Conversation) -> "ConversationResponse":
        return cls(id=str(c.id), title=c.title, status=c.status, created_at=c.created_at, updated_at=c.updated_at,
                   last_message_at=c.last_message_at, last_message_preview=c.last_message_preview)


class ConversationPage(BaseModel):
    items: list[ConversationResponse]
    total: int
    page: int
    page_size: int
    has_more: bool

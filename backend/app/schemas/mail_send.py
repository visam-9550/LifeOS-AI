"""Sending: the tool input/output and the REST shapes. The confirmation itself is Module 2's (ExecutionOut + plan hash): there is no second system."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.execution import ExecutionOut
from app.schemas.mail_drafts import DraftOut


class SendEmailIn(BaseModel):
    """What a SEND_EMAIL step carries. `content_hash` and `summary` are filled in by the server when the plan is registered (never by the model)."""
    draft: str = Field(default="latest", min_length=1, max_length=40, description="A draft id, or 'latest' for the most recent unsent draft")
    content_hash: str | None = Field(default=None, max_length=64)
    summary: str | None = Field(default=None, max_length=700)


class SendEmailOut(BaseModel):
    draft_id: str
    provider_message_id: str = Field(min_length=1, description="The provider's id for the sent message: its presence is what 'sent' means")
    thread_id: str | None = None
    to: list[str]
    subject: str
    account: str
    sent_at: datetime


class SendRequestOut(BaseModel):
    draft: DraftOut
    execution: ExecutionOut
    plan_hash: str | None = None
    summary: str = ""
    note: str = "Nothing has been sent. Review the exact content below, then confirm to send it."


class ConfirmSendIn(BaseModel):
    execution_id: str = Field(min_length=1, max_length=40)
    plan_hash: str = Field(min_length=1, max_length=128)


class ConfirmSendOut(BaseModel):
    draft: DraftOut
    execution: ExecutionOut
    outcome: str  # sent | failed (the provider refused) | unknown (may have been sent) | not_sent (refused before the provider was called)
    message: str


class ReconcileOut(BaseModel):
    draft: DraftOut
    found: bool
    message: str
    details: dict[str, Any] = {}

"""Email drafts: the model's body draft (untrusted) and the API shapes. Recipients, subject lines and threading come from the backend, never the model."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.schemas.lenient import LList, S

Tone = Literal["professional", "formal", "friendly", "concise", "persuasive", "polite", "technical", "casual", "apologetic"]
Length = Annotated[Literal["short", "medium", "long"], BeforeValidator(lambda v: "long" if isinstance(v, str) and v.strip().lower() == "detailed" else (v.strip().lower() if isinstance(v, str) else v))]
DraftStatus = Literal["GENERATED", "PENDING_REVIEW", "APPROVED", "SENDING", "SENT", "FAILED", "CANCELLED", "UNKNOWN"]


def _lower(v: Any) -> Any:
    return v.strip().lower() if isinstance(v, str) else v


# ---------------------------------------------------------------- model drafts (untrusted)
class BodyDraft(BaseModel):
    body: S(8000) = ""
    open_questions: LList(S(200)) = []


def _keep_lines(limit: int) -> Any:
    """Text cut to `limit` that keeps its line breaks (a paragraph may hold a short bullet list), with spaces tidied per line."""
    def clean(v: Any) -> str:
        text = str(v if v is not None else "").replace("\r", "")
        return "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()[:limit]
    return Annotated[str, BeforeValidator(clean)]


class StructuredReply(BaseModel):
    """The parts of an email the model writes. The backend assembles them, adds the owner's name and signature, and checks the result."""
    greeting: S(120) = ""
    paragraphs: LList(_keep_lines(2000)) = []
    closing: S(300) = ""
    sign_off: S(60) = ""
    open_questions: LList(S(200)) = []


class SubjectsDraft(BaseModel):
    subjects: LList(S(120)) = []


# ---------------------------------------------------------------- inputs
class DraftCreateIn(BaseModel):
    to: list[str] = Field(default_factory=list, max_length=100)
    cc: list[str] = Field(default_factory=list, max_length=100)
    bcc: list[str] = Field(default_factory=list, max_length=100)
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=20000)
    account_id: str | None = Field(default=None, max_length=40)
    thread_id: str | None = Field(default=None, max_length=128, description="Reply inside this conversation (the recipients and subject are then taken from it)")


class DraftGenerateIn(BaseModel):
    kind: Literal["new", "reply", "followup"] = "new"
    mode: Literal["generate", "improve"] = "generate"
    user_content: str | None = Field(default=None, max_length=8000, description="Improve mode: your own reply, which the AI polishes without changing its meaning")
    custom_tone: str | None = Field(default=None, max_length=120, description="A tone in your own words, e.g. 'warm but brief'")
    instruction: str = Field(default="", max_length=2000, description="What the email should say, in your words. Optional for a reply or follow-up: the AI then writes the most suitable reply itself")
    tone: Annotated[Tone, BeforeValidator(_lower)] = "professional"
    length: Length = "medium"
    to: list[str] = Field(default_factory=list, max_length=20, description="Recipients for a NEW email: you must give them, they are never invented")
    subject: str | None = Field(default=None, max_length=300)
    thread_id: str | None = Field(default=None, max_length=128)
    reply_all: bool = False
    action_item_id: str | None = Field(default=None, max_length=40, description="Draft a follow-up about this extracted action item")
    account_id: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _instruction_needed_for_new_mail(self):
        self.instruction = self.instruction.strip()
        self.user_content = (self.user_content or "").strip() or None
        self.custom_tone = " ".join((self.custom_tone or "").split()) or None
        if self.mode == "improve":
            if not self.user_content:
                raise ValueError("Write your reply first, then ask the AI to improve it.")
        elif not self.instruction and self.kind == "new" and not self.action_item_id:
            raise ValueError("Say what the email should say.")
        return self


class DraftPatchIn(BaseModel):
    to: list[str] | None = Field(default=None, max_length=100)
    cc: list[str] | None = Field(default=None, max_length=100)
    bcc: list[str] | None = Field(default=None, max_length=100)
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=20000)
    account_id: str | None = Field(default=None, max_length=40)
    restore_previous: bool = False


class RewriteIn(BaseModel):
    mode: Literal["grammar", "tone", "shorten", "expand", "custom"] = "grammar"
    tone: Annotated[Tone, BeforeValidator(_lower)] | None = None
    instruction: str | None = Field(default=None, max_length=1000)


# ---------------------------------------------------------------- outputs
class RecipientOut(BaseModel):
    email: str
    name: str | None = None


class AttachmentRef(BaseModel):
    id: str
    filename: str
    content_type: str
    size: int
    warning: str | None = None


class IssueOut(BaseModel):
    code: str
    message: str
    blocking: bool = True


class DraftOut(BaseModel):
    id: str
    status: str
    origin: str  # ai_generated | user_written | ai_rewritten
    kind: str  # new | reply | followup | manual
    account: str | None = None
    account_id: str | None = None
    to: list[RecipientOut] = []
    cc: list[RecipientOut] = []
    bcc: list[RecipientOut] = []
    subject: str = ""
    body: str = ""
    thread_id: str | None = None
    tone: str | None = None
    reply_mode: str | None = None  # generate | improve (AI-written drafts only)
    structure: dict[str, Any] | None = None  # greeting, body (paragraphs), closing, signature: how the AI-written email is laid out
    attachments: list[AttachmentRef] = []
    warnings: list[str] = []
    open_questions: list[str] = []
    issues: list[IssueOut] = []
    ready_to_send: bool = False
    editable: bool = True
    can_restore_previous: bool = False
    version: int = 1
    content_hash: str = ""
    provider_saved: bool = False
    provider_stale: bool = False
    sent_at: datetime | None = None
    provider_message_id: str | None = None
    send_outcome: str | None = None  # sent | failed | unknown
    send_error: str | None = None
    execution_id: str | None = None
    source: dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime


class DraftListOut(BaseModel):
    items: list[DraftOut]
    note: str = "AI-generated drafts are suggestions. Nothing is sent without your explicit confirmation of the exact content."


class SubjectsOut(BaseModel):
    subjects: list[str]
    note: str = "Options only: none is applied until you choose one."


class PreviewOut(BaseModel):
    draft: DraftOut
    from_address: str | None
    rendered: dict[str, Any]
    issues: list[IssueOut]
    ready_to_send: bool
    note: str = "This is exactly what would be sent. Changing anything afterwards means it must be reviewed and confirmed again."

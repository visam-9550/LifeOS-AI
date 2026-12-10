"""Summaries, classification and action items: LLM drafts (untrusted) and API shapes."""
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.lenient import LList, S


def _norm(v: Any) -> str:
    return str(v or "").strip().lower().replace(" ", "_").replace("-", "_")


def _bool(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "yes", "1")


# ---------------------------------------------------------------- drafts
class EvidenceDraft(BaseModel):
    text: S(400) = ""
    quote: S(300) = ""
    message_id: S(64) = ""


class CommitmentDraft(EvidenceDraft):
    who: S(120) = ""
    deadline_text: S(100) = ""


class ImportantDraft(BaseModel):
    message_id: S(64) = ""
    reason: S(300) = ""


class ThreadSummaryDraft(BaseModel):
    topic: S(200) = ""
    summary: S(1500) = ""
    important_messages: LList(ImportantDraft) = []
    decisions: LList(EvidenceDraft) = []
    questions: LList(EvidenceDraft) = []
    commitments: LList(CommitmentDraft) = []
    deadlines: LList(EvidenceDraft) = []
    pending_responses: LList(EvidenceDraft) = []
    next_actions: LList(S(300)) = []
    relevant_dates: LList(S(100)) = []


class ClassificationItemDraft(BaseModel):
    message_id: S(64) = ""
    category: Annotated[str, BeforeValidator(_norm)] = "other"
    priority: Annotated[str, BeforeValidator(_norm)] = "medium"
    action_required: Annotated[bool, BeforeValidator(_bool)] = False
    reason: S(300) = ""
    deadline_text: S(100) = ""
    deadline_quote: S(200) = ""


class ClassificationDraft(BaseModel):
    items: LList(ClassificationItemDraft) = []


class ActionItemDraft(BaseModel):
    text: S(300) = ""
    kind: Annotated[str, BeforeValidator(_norm)] = "request"
    quote: S(300) = ""
    message_id: S(64) = ""
    deadline_text: S(100) = ""
    suggested_date_text: S(100) = ""
    responsible: S(120) = ""
    direction: Annotated[str, BeforeValidator(_norm)] = "unclear"


class ActionsDraft(BaseModel):
    items: LList(ActionItemDraft) = []


# ---------------------------------------------------------------- inputs
class SummarizeIn(BaseModel):
    account_id: str | None = Field(default=None, max_length=40)
    refresh: bool = False


class ClassifyIn(BaseModel):
    message_ids: list[str] = Field(min_length=1, max_length=20)
    account_id: str | None = Field(default=None, max_length=40)


class ExtractActionsIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=128)
    account_id: str | None = Field(default=None, max_length=40)
    auto: bool = False  # opening a conversation: skip it when every email in it was already checked


class ActionScanIn(BaseModel):
    days: int = Field(default=14, ge=1, le=60)
    limit: int = Field(default=10, ge=1, le=20, description="Conversations checked per call; call again while `remaining` > 0")
    account_id: str | None = Field(default=None, max_length=40)


class ActionScanOut(BaseModel):
    account: str | None = None
    conversations: int = 0  # recent inbox conversations looked at
    checked: int = 0  # checked now (the model was asked)
    skipped: int = 0  # already checked earlier, or adverts / social notifications
    failed: int = 0  # could not be checked this time; tried again on the next scan
    new: int = 0  # new action items found
    remaining: int = 0  # not checked yet: call again
    running: bool = False  # another scan for this user is in progress
    note: str = "Each email is checked once; a conversation is looked at again only when a new email arrives in it. Nothing in your mailbox changes."


# ---------------------------------------------------------------- outputs
class ParticipantOut(BaseModel):
    email: str
    name: str | None = None
    messages_sent: int = 0
    is_you: bool = False


class EvidenceOut(BaseModel):
    text: str
    quote: str
    message_id: str | None = None
    who: str | None = None
    deadline_text: str | None = None


class SummaryOut(BaseModel):
    thread_id: str
    account: str
    topic: str
    summary: str
    participants: list[ParticipantOut]
    message_count: int
    first_date: datetime | None = None
    last_date: datetime | None = None
    important_messages: list[dict[str, Any]]
    decisions: list[EvidenceOut]
    questions: list[EvidenceOut]
    commitments: list[EvidenceOut]
    deadlines: list[EvidenceOut]
    pending_responses: list[EvidenceOut]
    next_actions: list[str]
    relevant_dates: list[str]
    source: dict[str, Any]
    dropped_unsupported: int = 0
    truncated: bool = False
    cached: bool = False
    generated_at: datetime
    origin: str = "generated"
    note: str = ("Summarised from the actual messages in your mailbox. Each decision, question, commitment, deadline and pending reply quotes the email it came from; "
                 "anything that could not be tied to the text was left out.")


class ClassifiedOut(BaseModel):
    message_id: str
    thread_id: str
    subject: str
    sender: str | None = None
    category: str
    priority: str
    action_required: bool
    reason: str = ""
    deadline_text: str | None = None
    has_attachments: bool = False
    attachment_names: list[str] = []
    suspicious: bool = False
    signals: list[dict[str, str]] = []
    cached: bool = False


class ClassifyOut(BaseModel):
    items: list[ClassifiedOut]
    categories: list[str]
    note: str = "Labels only. Nothing in your mailbox was moved, archived, deleted or changed."


class ImportantOut(BaseModel):
    account: str
    items: list[ClassifiedOut]
    scanned: int
    more_exist: bool
    note: str = "Chosen from your most recent messages (a bounded scan), using the labels above. Nothing was changed in your mailbox."


class ActionItemOut(BaseModel):
    id: str
    text: str
    kind: str  # commitment | request | suggestion
    direction: str  # mine | theirs | unclear
    quote: str
    thread_id: str
    message_id: str | None = None
    account: str
    deadline_text: str | None = None
    deadline_date: str | None = None
    suggested_date_text: str | None = None
    responsible: str | None = None
    status: str  # open | converted | dismissed
    converted_to: dict[str, Any] | None = None
    created_at: datetime


class ActionListOut(BaseModel):
    items: list[ActionItemOut]
    thread_id: str | None = None
    new: int = 0
    dropped_unsupported: int = 0
    already_checked: bool = False  # the conversation had no email the model had not seen, so it was not asked again
    note: str = ("Found in your mail and shown as suggestions. Nothing becomes a task, reminder or event unless you ask for it. "
                 "Commitments, requests and suggestions are kept apart.")


class ConvertTaskIn(BaseModel):
    due_date: str | None = Field(default=None, max_length=40, description="Overrides the deadline found in the email")
    priority: Annotated[str, BeforeValidator(_norm)] = "medium"


class ConvertReminderIn(BaseModel):
    remind_at: str = Field(min_length=8, max_length=40, description="ISO-8601 date-time in your timezone")


class ConvertEventIn(BaseModel):
    start: str | None = Field(default=None, max_length=40, description="ISO date (all-day) or date-time; default: the deadline found in the email")
    end: str | None = Field(default=None, max_length=40)
    duration_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    calendar: str | None = Field(default=None, max_length=300)


class ConvertedOut(BaseModel):
    item: ActionItemOut
    created: dict[str, Any]
    note: str = "Created because you asked. It is now in your Planner."

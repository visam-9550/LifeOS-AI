"""Attachments, follow-ups and communication insights: model drafts (untrusted) and API shapes."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.lenient import LList, S
from app.schemas.mail_drafts import DraftOut
from app.schemas.mail_read import AttachmentOut


# ---------------------------------------------------------------- model drafts
class AttachmentSummaryDraft(BaseModel):
    summary: S(1500) = ""
    key_points: LList(S(300)) = []
    suspicious: bool = False


# ---------------------------------------------------------------- attachments
class AttachmentListOut(BaseModel):
    message_id: str
    items: list[AttachmentOut]
    note: str = "Names, types and sizes only. Nothing was opened. Executables, scripts, macro documents and HTML are never read."


class AttachmentTextOut(BaseModel):
    message_id: str
    attachment_id: str
    filename: str
    text: str
    truncated: bool
    untrusted_content: bool = True
    injection_suspected: bool = False
    note: str = "The file's own text, shown as received. It is never treated as instructions."


class AttachmentSummaryOut(BaseModel):
    message_id: str
    attachment_id: str
    filename: str
    summary: str
    key_points: list[str]
    injection_suspected: bool = False
    truncated: bool = False
    note: str = "Summarised from the file's real text. Only plain-text types are read (PDF and Office files are not supported yet)."


class DraftAttachmentOut(BaseModel):
    id: str
    filename: str
    content_type: str
    size: int
    scan_status: str  # clean | not_scanned
    scan_engine: str
    note: str = "Attached because you added it. Attachments are never added or sent automatically."


# ---------------------------------------------------------------- follow-ups
class FollowUpItem(BaseModel):
    thread_id: str
    subject: str
    other_party: str | None = None
    direction: str  # you_owe (waiting on YOUR reply) | they_owe (waiting on THEIR reply)
    last_message_id: str
    last_message_date: datetime | None = None
    days_waiting: int
    snippet: str = ""
    has_reminder: bool = False


class CommitmentItem(BaseModel):
    id: str
    text: str
    thread_id: str
    deadline_text: str | None = None
    deadline_date: str | None = None
    overdue: bool = False


class FollowUpsOut(BaseModel):
    account: str
    days: int
    awaiting_your_reply: list[FollowUpItem]
    awaiting_their_reply: list[FollowUpItem]
    your_open_commitments: list[CommitmentItem]
    scanned_threads: int
    more_exist: bool
    note: str = ("Worked out from the real conversations in a bounded scan of your recent mail (not the whole mailbox). A thread counts as waiting when its newest "
                 "message is the other person's (waiting on you) or yours with a question or request (waiting on them) and it is older than the number of days chosen.")


class RemindIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=128)
    remind_at: str = Field(min_length=8, max_length=40, description="ISO-8601 date-time in your timezone")
    account_id: str | None = Field(default=None, max_length=40)


class RemindOut(BaseModel):
    item_id: str
    reminder_id: str | None
    already_existed: bool
    note: str


# ---------------------------------------------------------------- insights
class SenderStat(BaseModel):
    email: str
    name: str | None = None
    messages: int


class InsightsOut(BaseModel):
    account: str
    days: int
    scanned: int
    more_exist: bool
    unread: int
    with_attachments_estimate: int | None = Field(default=None, description="The mail provider's own estimate: a metadata search cannot see attachments")
    top_senders: list[SenderStat]
    by_weekday: dict[str, int]
    by_day: list[dict[str, Any]]
    classified: int
    by_category: dict[str, int]
    by_priority: dict[str, int]
    drafts: dict[str, int]
    action_items: dict[str, int]
    note: str = ("Counted from a bounded scan of your recent inbox plus your own LifeOS records. Categories cover only the messages already classified. "
                 "Nothing here is estimated.")


class AttachmentAddedOut(BaseModel):
    draft: DraftOut
    attachment: DraftAttachmentOut


class MailCountsOut(BaseModel):
    """Numbers for the folders and tabs. `null` means "not known right now" (never a guess)."""
    account: str
    mailbox: dict[str, int] = {}  # all_mail, inbox, inbox_unread, starred, sent, drafts: the provider's own exact totals
    action_items: int | None = None  # open action items found in your mail
    drafts: int | None = None  # LifeOS drafts not yet sent or cancelled
    important: int | None = None  # important emails that match your preferences (recently rated)
    follow_ups: int | None = None  # conversations waiting for your reply or theirs (recalculated every few minutes)

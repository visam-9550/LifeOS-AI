"""Personalised email importance: the user's preferences, the model's draft verdict (untrusted), the validated result and the user's feedback.

The model drafts a verdict from the email and the user's own settings. The backend decides: sender importance, the final priority (VIP floor, exclusion
cap, critical gate, learned adjustment), whether a deadline is real (it must be quoted from the email) and what is stored.
"""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator

from app.schemas.lenient import LList, S
from app.schemas.mail_analysis import _bool, _norm

PRIORITIES = ("critical", "high", "medium", "low")
Priority = Literal["critical", "high", "medium", "low"]

# (key, label). Keys are what is stored; labels are what the UI shows. Order is the order in the settings screen.
CATEGORY_OPTIONS: list[tuple[str, str]] = [
    ("work_related", "Work-related emails"), ("managers_leads", "Emails from managers and team leads"), ("colleagues", "Emails from colleagues and team members"),
    ("clients_customers", "Client and customer communications"), ("business_opportunities", "Business opportunities and partnerships"),
    ("job_opportunities", "Job opportunities and recruitment emails"), ("interviews_applications", "Interview invitations and job application updates"),
    ("financial_banking", "Financial and banking notifications"), ("payments_invoices", "Payment confirmations and invoices"), ("bills_reminders", "Bills and payment reminders"),
    ("government_official", "Government and official communications"), ("education_learning", "Education, courses and certifications"),
    ("meetings_calendar", "Meetings and calendar invitations"), ("project_updates", "Project updates and task-related emails"), ("personal_family", "Personal and family communications"),
    ("travel", "Travel bookings and travel updates"), ("security_alerts", "Security alerts and account notifications"), ("customer_support", "Customer support and service requests"),
    ("deadlines_urgent", "Emails containing deadlines or urgent requests"),
]
ACTION_OPTIONS: list[tuple[str, str]] = [
    ("reply", "Emails requiring a reply"), ("approval", "Emails requiring approval"), ("deadline", "Emails containing deadlines"),
    ("document_submission", "Emails requiring document submission"), ("payment", "Emails requiring payment"), ("meeting_request", "Emails containing meeting requests"),
    ("follow_up", "Emails requiring follow-up"), ("decision", "Emails containing important decisions"), ("status_update", "Emails providing important status updates"),
    ("information_only", "Important information that needs no action"),
]
EXCLUSION_OPTIONS: list[tuple[str, str]] = [
    ("promotional", "Promotional emails"), ("newsletters", "Marketing newsletters"), ("social_media", "Social media notifications"),
    ("advertisements", "Unsolicited advertisements"), ("product_announcements", "General product announcements"),
    ("automated_notifications", "Unwanted automated notifications"), ("unrelated_newsletters", "Unrelated newsletters"),
]
CATEGORY_KEYS = tuple(k for k, _ in CATEGORY_OPTIONS)
ACTION_KEYS = tuple(k for k, _ in ACTION_OPTIONS)
EXCLUSION_KEYS = tuple(k for k, _ in EXCLUSION_OPTIONS)
# What the model may call an email besides the user's categories. These are all "ordinary mail" labels used for exclusions.
OTHER_CATEGORIES = ("promotional", "newsletters", "social_media", "advertisements", "product_announcements", "automated_notifications", "unrelated_newsletters", "other")
# Mail that can be automated yet matters: an exclusion never caps these (a bank alert, an invoice, a security notice).
NEVER_CAPPED = {"financial_banking", "payments_invoices", "bills_reminders", "security_alerts", "government_official", "customer_support", "deadlines_urgent",
                "interviews_applications", "meetings_calendar"}
MAIL_TYPES = ("personal", "transactional", "notification", "marketing", "newsletter", "social")
ACTION_TYPES = ("reply", "approval", "payment", "document_submission", "meeting_request", "follow_up", "decision", "deadline", "review", "none")
SENDER_ROLES = ("manager", "client", "colleague", "customer", "family", "other")

DEFAULT_PRIORITY_NOTES = {
    "critical": "Needs immediate attention: critical security alerts, urgent business problems, imminent deadlines.",
    "high": "Important and needs a response or action soon.",
    "medium": "Relevant: worth reviewing.",
    "low": "Informational: no action needed soon.",
}


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _clean_list(values: Any, limit: int, max_items: int) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError("Send a list.")
    seen: dict[str, str] = {}
    for v in values:
        t = _clean_text(v, limit)
        if t:
            seen.setdefault(t.lower(), t)
    return list(seen.values())[:max_items]


class SenderPref(BaseModel):
    """A person, address or domain that deserves attention. `kind` says how `value` is matched against the sender."""
    kind: Literal["email", "domain", "name"] = "email"
    value: str = Field(min_length=1, max_length=120)
    role: Annotated[Literal["manager", "client", "colleague", "customer", "family", "other"], BeforeValidator(_norm)] = "other"
    vip: bool = False

    @field_validator("value")
    @classmethod
    def _value(cls, v: str) -> str:
        v = " ".join(v.split()).lower().lstrip("@")
        if not v:
            raise ValueError("Enter an email address, a domain or a name.")
        return v


class PreferencesIn(BaseModel):
    categories: list[Literal[*CATEGORY_KEYS]] = Field(default_factory=list, max_length=30, description="Which kinds of email matter to you")
    custom_categories: list[str] = Field(default_factory=list, max_length=20, description="Your own kinds of important email")
    senders: list[SenderPref] = Field(default_factory=list, max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=60, description="Words, phrases and topics that signal importance (meaning is matched, not only the exact words)")
    priority_notes: dict[Priority, str] = Field(default_factory=dict, description="In your words: what each level means to you")
    action_types: list[Literal[*ACTION_KEYS]] = Field(default_factory=list, max_length=20)
    exclusions: list[Literal[*EXCLUSION_KEYS]] = Field(default_factory=list, max_length=20)
    custom_exclusions: list[str] = Field(default_factory=list, max_length=20)
    reply_name: str | None = Field(default=None, max_length=80, description="The name used to sign AI-written replies")
    reply_signature: str | None = Field(default=None, max_length=500, description="Your own sign-off block; replaces the generated one when set")
    learning_enabled: bool = True

    @field_validator("categories", "action_types", "exclusions", mode="after")
    @classmethod
    def _dedupe(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @field_validator("custom_categories", "custom_exclusions", mode="before")
    @classmethod
    def _custom(cls, v: Any) -> list[str]:
        return _clean_list(v, 60, 20)

    @field_validator("keywords", mode="before")
    @classmethod
    def _keywords(cls, v: Any) -> list[str]:
        return _clean_list(v, 80, 60)

    @field_validator("priority_notes", mode="after")
    @classmethod
    def _notes(cls, v: dict[str, str]) -> dict[str, str]:
        return {k: _clean_text(t, 300) for k, t in v.items() if _clean_text(t, 300)}

    @field_validator("reply_name", mode="before")
    @classmethod
    def _name(cls, v: Any) -> str | None:
        return _clean_text(v, 80) or None

    @field_validator("reply_signature", mode="before")
    @classmethod
    def _sig(cls, v: Any) -> str | None:
        text = "\n".join(line.rstrip() for line in str(v or "").replace("\r", "").split("\n")).strip()
        return text[:500] or None


class OptionOut(BaseModel):
    key: str
    label: str


class OptionsOut(BaseModel):
    categories: list[OptionOut]
    actions: list[OptionOut]
    exclusions: list[OptionOut]
    default_priority_notes: dict[str, str]


class LearnedItemOut(BaseModel):
    kind: Literal["sender", "category"]
    key: str
    direction: Literal["up", "down"]
    up: int
    down: int
    applied: bool  # false when one of your own settings overrides it (a VIP sender, a category you chose)
    note: str


class PreferencesOut(PreferencesIn):
    account: str
    configured: bool
    version: int
    options: OptionsOut
    learned: list[LearnedItemOut] = []
    updated_at: datetime | None = None
    note: str = ("These are your own settings. They tell the AI what matters to you; they never allow it to send, delete, archive or change anything. "
                 "What the app learns from your corrections is listed under 'Learned' and you can switch it off or remove any item.")


# ---------------------------------------------------------------- model draft (untrusted)
class PriorityItemDraft(BaseModel):
    # Order matters: the model writes these top to bottom, so it first says what the email IS, then how it fits the owner, then the priority.
    message_id: S(64) = ""
    n: int | None = None  # the email's number in the prompt: a fallback when a long provider id is copied wrongly
    summary: S(300) = ""
    mail_type: Annotated[str, BeforeValidator(_norm)] = ""  # personal | transactional | notification | marketing | newsletter | social
    category: Annotated[str, BeforeValidator(_norm)] = "other"
    matched_kinds: LList(S(120)) = []  # names of the kinds of email the OWNER chose that this email is (checked against the owner's own list)
    related_keyword: S(80) = ""
    requires_action: Annotated[bool, BeforeValidator(_bool)] = False
    action_type: Annotated[str, BeforeValidator(_norm)] = "none"
    deadline_text: S(100) = ""
    importance_reason: S(300) = ""
    recommended_action: S(300) = ""
    priority: Annotated[str, BeforeValidator(_norm)] = "medium"
    confidence: float = 0.5

    @field_validator("n", mode="before")
    @classmethod
    def _n(cls, v: Any) -> int | None:
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v: Any) -> float:
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5


class PriorityDraft(BaseModel):
    items: LList(PriorityItemDraft) = []


# ---------------------------------------------------------------- results
class PriorityResultOut(BaseModel):
    """The shape the brief asks for, plus what the dashboard needs (no email body is ever stored or returned here)."""
    email_id: str
    thread_id: str
    subject: str = ""
    sender_name: str | None = None
    sender_email: str | None = None
    received_at: datetime | None = None
    has_attachments: bool = False
    is_important: bool
    priority: Priority
    category: str
    sender_importance: Literal["vip", "high", "normal", "low"]
    requires_action: bool
    action_type: str
    deadline: str | None = None
    summary: str = ""
    importance_reason: str = ""
    recommended_action: str = ""
    confidence: float = 0.0
    mail_type: str = "personal"  # personal | transactional | notification | marketing | newsletter | social
    matches_preferences: bool = False  # true only when the email matches something you told us matters (always false until you set preferences)
    signals: list[str] = []  # why, computed by fixed rules from your settings (not by the model)
    suspicious: bool = False
    user_corrected: bool = False
    dismissed: bool = False
    analyzed_at: datetime | None = None


class AnalyzeIn(BaseModel):
    days: int = Field(default=7, ge=1, le=30)
    limit: int = Field(default=30, ge=1, le=30)
    message_ids: list[str] | None = Field(default=None, max_length=20, description="Analyse these messages instead of scanning recent mail")
    account_id: str | None = Field(default=None, max_length=40)
    refresh: bool = False


class PriorityCounts(BaseModel):
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    needs_reply: int = 0
    needs_action: int = 0
    has_deadline: int = 0
    vip_senders: int = 0


class PriorityListOut(BaseModel):
    account: str
    items: list[PriorityResultOut]
    counts: PriorityCounts
    scanned: int = 0
    more_exist: bool = False
    configured: bool = False
    stale: int = 0  # verdicts made under earlier preferences: not shown; analyse again to rate them with the current preferences
    note: str = ("Chosen by comparing your recent messages with the settings you chose. A bounded scan of recent mail, not your whole mailbox. "
                 "Nothing in your mailbox was moved, archived, deleted or changed.")


class FeedbackIn(BaseModel):
    message_id: str = Field(min_length=1, max_length=64)
    action: Literal["mark_important", "mark_not_important", "change_priority", "dismiss", "correct_category", "restore"]
    priority: Priority | None = None
    category: str | None = Field(default=None, max_length=60)
    account_id: str | None = Field(default=None, max_length=40)

    @field_validator("category", mode="before")
    @classmethod
    def _cat(cls, v: Any) -> str | None:
        return _clean_text(v, 60).lower().replace(" ", "_") or None


class FeedbackOut(BaseModel):
    result: PriorityResultOut
    learned: list[LearnedItemOut]
    note: str = "Saved. It changes how this email is shown and, if learning is on, how similar mail is ranked. You can review or remove what was learned in your settings."

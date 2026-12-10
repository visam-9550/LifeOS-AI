"""The provider-independent email contract.

Business logic (search, summaries, drafts, sending) talks ONLY to `EmailProvider` and these types. Nothing outside gmail.py knows what a
Gmail JSON payload looks like, so an Outlook adapter can be added by implementing this interface.

Message ids, thread ids and attachment ids are the PROVIDER's identifiers: we reference mail, we do not copy the mailbox.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Capability = Literal["read", "compose"]


class AccountRef(BaseModel):
    """Which connected account a call is for. Carries NO secrets: the provider fetches tokens itself through its token source."""
    connection_id: str
    user_id: str
    email: str
    scopes: list[str] = []

    @property
    def can_compose(self) -> bool:
        return "compose" in self.capabilities

    @property
    def capabilities(self) -> set[str]:
        out = set()
        if any(s.endswith("gmail.readonly") or s.endswith("gmail.modify") or s == "mail.read" for s in self.scopes):
            out.add("read")
        if any(s.endswith("gmail.compose") or s.endswith("gmail.modify") or s.endswith("gmail.send") or s == "mail.send" for s in self.scopes):
            out.add("compose")
        return out


class EmailAddress(BaseModel):
    email: str
    name: str | None = None

    def display(self) -> str:
        return f"{self.name} <{self.email}>" if self.name else self.email


class AttachmentMeta(BaseModel):
    id: str
    message_id: str
    filename: str
    content_type: str
    size: int = 0


class MessageSummary(BaseModel):
    id: str
    thread_id: str
    subject: str = ""
    sender: EmailAddress | None = None
    to: list[EmailAddress] = []
    date: datetime | None = None
    snippet: str = ""
    unread: bool = False
    starred: bool = False
    has_attachments: bool = False
    labels: list[str] = []


class Message(MessageSummary):
    cc: list[EmailAddress] = []
    body_text: str = ""  # plain text, bounded
    body_truncated: bool = False
    rfc822_message_id: str | None = None  # the Message-ID header (for threading replies and for reconciling sends)
    references: str | None = None
    in_reply_to: str | None = None
    list_unsubscribe: bool = False
    auth_results: str | None = None  # raw Authentication-Results (spf/dkim/dmarc), if the provider gave one
    attachments: list[AttachmentMeta] = []


class Thread(BaseModel):
    id: str
    messages: list[Message]
    truncated: bool = False  # more messages exist than we were allowed to read


class SearchQuery(BaseModel):
    """A VALIDATED search: structured fields, never a raw model-written query string."""
    text: str | None = Field(default=None, max_length=200)
    sender: str | None = Field(default=None, max_length=200)
    recipient: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=200)
    after: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    before: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    unread: bool | None = None
    starred: bool | None = None
    has_attachment: bool | None = None
    folder: Literal["inbox", "sent", "drafts", "anywhere"] = "anywhere"
    page_size: int = Field(default=20, ge=1, le=50)
    page_token: str | None = Field(default=None, max_length=500)


class SearchPage(BaseModel):
    items: list[MessageSummary]
    next_page_token: str | None = None
    estimated_total: int | None = None


class OutgoingAttachment(BaseModel):
    filename: str
    content_type: str
    data: bytes = Field(repr=False)


class DraftPayload(BaseModel):
    to: list[EmailAddress]
    cc: list[EmailAddress] = []
    bcc: list[EmailAddress] = []
    subject: str
    body: str
    thread_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    attachments: list[OutgoingAttachment] = []
    client_message_id: str | None = None  # a Message-ID we generated: lets us find the message later if a send's outcome is unknown


class ProviderDraft(BaseModel):
    id: str
    message_id: str | None = None


class SendResult(BaseModel):
    message_id: str  # the provider's id: its presence is what "sent" means
    thread_id: str | None = None


class OAuthTokens(BaseModel):
    access_token: str = Field(repr=False)
    refresh_token: str | None = Field(default=None, repr=False)
    expires_at: datetime
    scopes: list[str]


class AccountIdentity(BaseModel):
    email: str
    name: str | None = None


class EmailProvider(ABC):
    """What every provider must do. `account` identifies the connection; credentials never appear in these signatures."""
    name: str

    # ---- OAuth lifecycle (connect / disconnect)
    @abstractmethod
    def authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str, access: Literal["read", "read_write"], login_hint: str | None = None,
                          extra_scopes: tuple[str, ...] = ()) -> str: ...

    @abstractmethod
    async def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> tuple[OAuthTokens, AccountIdentity]: ...

    @abstractmethod
    async def refresh(self, refresh_token: str) -> OAuthTokens: ...

    @abstractmethod
    async def revoke(self, token: str) -> None: ...

    # ---- reading
    @abstractmethod
    async def search(self, account: AccountRef, query: SearchQuery) -> SearchPage: ...

    @abstractmethod
    async def get_message(self, account: AccountRef, message_id: str) -> Message: ...

    @abstractmethod
    async def get_thread(self, account: AccountRef, thread_id: str, *, max_messages: int) -> Thread: ...

    @abstractmethod
    async def list_attachments(self, account: AccountRef, message_id: str) -> list[AttachmentMeta]: ...

    @abstractmethod
    async def download_attachment(self, account: AccountRef, message_id: str, attachment_id: str, *, max_bytes: int) -> bytes: ...

    # ---- composing and sending
    @abstractmethod
    async def create_draft(self, account: AccountRef, payload: DraftPayload) -> ProviderDraft: ...

    @abstractmethod
    async def update_draft(self, account: AccountRef, draft_id: str, payload: DraftPayload) -> ProviderDraft: ...

    @abstractmethod
    async def delete_draft(self, account: AccountRef, draft_id: str) -> None: ...

    @abstractmethod
    async def send(self, account: AccountRef, payload: DraftPayload) -> SendResult:
        """Must raise EmailSendUnknownError (never a plain error) when the request may have reached the provider but no answer was received."""

    @abstractmethod
    async def find_sent(self, account: AccountRef, client_message_id: str) -> SendResult | None: ...

    async def mailbox_counts(self, account: AccountRef) -> dict[str, int]:
        """Totals the provider keeps itself: all_mail, inbox, inbox_unread, starred, sent, drafts. Missing keys mean "not known"."""
        return {}

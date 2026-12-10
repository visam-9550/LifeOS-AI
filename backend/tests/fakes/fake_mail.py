"""An in-memory email provider for tests. It implements the SAME contract as GmailProvider, records every call, and can be told to fail
in the ways real providers fail (timeouts, revoked grants, ambiguous sends). No real mail is ever read or sent by any test."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import parse_qs, urlparse

from app.core.errors import (EmailProviderUnavailableError, EmailReauthRequiredError, EmailSendUnknownError, RecordNotFoundError)
from app.mail.providers.base import (AccountIdentity, AccountRef, AttachmentMeta, DraftPayload, EmailAddress, EmailProvider, Message, MessageSummary,
                                     OAuthTokens, ProviderDraft, SearchPage, SearchQuery, SendResult, Thread)

SCOPE_BASE = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
READ = "https://www.googleapis.com/auth/gmail.readonly"
COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
NOW = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


def addr(email: str, name: str | None = None) -> EmailAddress:
    return EmailAddress(email=email, name=name)


def make_message(mid: str, thread: str, subject: str, sender: str, body: str, *, to: str = "me@example.com", days_ago: float = 1, unread: bool = False,
                 starred: bool = False, attachments: list[AttachmentMeta] | None = None, rfc: str | None = None, auth: str | None = None,
                 unsubscribe: bool = False, cc: list[str] | None = None) -> Message:
    atts = attachments or []
    return Message(id=mid, thread_id=thread, subject=subject, sender=addr(sender, sender.split("@")[0].title()), to=[addr(to)],
                   cc=[addr(c) for c in (cc or [])], date=NOW - timedelta(days=days_ago), snippet=body[:100], unread=unread, starred=starred,
                   has_attachments=bool(atts), labels=(["UNREAD"] if unread else []), body_text=body, rfc822_message_id=rfc or f"<{mid}@mail.example.com>",
                   attachments=atts, auth_results=auth, list_unsubscribe=unsubscribe)


class FakeProvider(EmailProvider):
    name = "gmail"

    def __init__(self) -> None:
        self.messages: dict[str, Message] = {}
        self.attachment_data: dict[tuple[str, str], bytes] = {}
        self.calls: list[tuple] = []
        self.sent: list[dict] = []
        self.provider_drafts: dict[str, DraftPayload] = {}
        self.identity = AccountIdentity(email="me@example.com", name="Me Example")
        self.grant_scopes: list[str] | None = None  # None: derived from the requested access
        self.revoked = False  # refresh answers invalid_grant
        self.refreshes = 0
        self.revoke_calls: list[str] = []
        self.send_mode: Literal["ok", "fail", "unknown", "unknown_but_sent", "no_id", "reauth"] = "ok"
        self.fail_reads: Exception | None = None
        self._access: str = "read_write"
        self._extra: list[str] = []
        self._counter = 0

    # ---- helpers for tests
    def add(self, *messages: Message) -> None:
        for m in messages:
            self.messages[m.id] = m

    def thread_messages(self, thread_id: str) -> list[Message]:
        return sorted((m for m in self.messages.values() if m.thread_id == thread_id), key=lambda m: m.date or NOW)

    def _read(self, *call) -> None:
        self.calls.append(call)
        if self.fail_reads:
            raise self.fail_reads

    # ---- OAuth
    def authorization_url(self, *, state, code_challenge, redirect_uri, access, login_hint=None, extra_scopes=()) -> str:
        self._access = access
        self._extra = list(extra_scopes)
        self.calls.append(("authorization_url", access, redirect_uri))
        return f"https://accounts.fake/auth?state={state}&challenge={code_challenge}&access={access}&redirect_uri={redirect_uri}"

    async def exchange_code(self, *, code, code_verifier, redirect_uri):
        self.calls.append(("exchange_code", code, code_verifier, redirect_uri))
        scopes = self.grant_scopes if self.grant_scopes is not None else [*SCOPE_BASE, READ, *([COMPOSE] if self._access == "read_write" else []), *self._extra]
        return (OAuthTokens(access_token="fake-access-token-1", refresh_token="fake-refresh-token-1", expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                            scopes=scopes), self.identity)

    async def refresh(self, refresh_token):
        self.calls.append(("refresh",))
        if self.revoked:
            raise EmailReauthRequiredError()
        self.refreshes += 1
        return OAuthTokens(access_token=f"fake-access-token-r{self.refreshes}", refresh_token=refresh_token, expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                           scopes=[*SCOPE_BASE, READ, COMPOSE])

    async def revoke(self, token):
        self.revoke_calls.append(token)

    # ---- reading
    async def search(self, account, query: SearchQuery) -> SearchPage:
        self._read("search", account.email, query)
        items = []
        for m in sorted(self.messages.values(), key=lambda x: x.date or NOW, reverse=True):
            s = m.sender.email if m.sender else ""
            if query.sender and query.sender.lower() not in s.lower() and query.sender.lower() not in (m.sender.name or "").lower():
                continue
            if query.recipient and not any(query.recipient.lower() in t.email for t in m.to):
                continue
            if query.subject and query.subject.lower() not in m.subject.lower():
                continue
            if query.text and query.text.lower() not in (m.subject + " " + m.body_text).lower():
                continue
            if query.unread and not m.unread:
                continue
            if query.starred and not m.starred:
                continue
            if query.has_attachment and not m.has_attachments:
                continue
            if query.after and m.date and m.date.date().isoformat() < query.after:
                continue
            if query.before and m.date and m.date.date().isoformat() >= query.before:
                continue
            items.append(MessageSummary(**m.model_dump(include=set(MessageSummary.model_fields))))
        start = int(query.page_token or 0)
        page = items[start:start + query.page_size]
        more = start + query.page_size < len(items)
        return SearchPage(items=page, next_page_token=str(start + query.page_size) if more else None, estimated_total=len(items))

    async def get_message(self, account, message_id) -> Message:
        self._read("get_message", account.email, message_id)
        if message_id not in self.messages:
            raise RecordNotFoundError("That email was not found in this account.")
        return self.messages[message_id]

    async def get_thread(self, account, thread_id, *, max_messages) -> Thread:
        self._read("get_thread", account.email, thread_id)
        msgs = self.thread_messages(thread_id)
        if not msgs:
            raise RecordNotFoundError("That conversation was not found in this account.")
        return Thread(id=thread_id, messages=msgs[-max_messages:], truncated=len(msgs) > max_messages)

    async def list_attachments(self, account, message_id):
        return (await self.get_message(account, message_id)).attachments

    async def download_attachment(self, account, message_id, attachment_id, *, max_bytes) -> bytes:
        self._read("download_attachment", account.email, message_id, attachment_id)
        data = self.attachment_data.get((message_id, attachment_id))
        if data is None:
            raise RecordNotFoundError("That attachment was not found.")
        if len(data) > max_bytes:
            raise EmailProviderUnavailableError("That attachment is too large to read.")
        return data

    # ---- composing and sending
    async def create_draft(self, account, payload):
        self.calls.append(("create_draft", account.email, payload.subject))
        self._counter += 1
        did = f"pd{self._counter}"
        self.provider_drafts[did] = payload
        return ProviderDraft(id=did, message_id=f"pm{self._counter}")

    async def update_draft(self, account, draft_id, payload):
        self.calls.append(("update_draft", account.email, draft_id))
        if draft_id not in self.provider_drafts:
            raise RecordNotFoundError()
        self.provider_drafts[draft_id] = payload
        return ProviderDraft(id=draft_id)

    async def delete_draft(self, account, draft_id):
        self.calls.append(("delete_draft", account.email, draft_id))
        self.provider_drafts.pop(draft_id, None)

    async def send(self, account, payload) -> SendResult:
        self.calls.append(("send", account.email, payload.subject))
        mode = self.send_mode
        if mode == "reauth":
            raise EmailReauthRequiredError()
        if mode == "fail":
            raise EmailProviderUnavailableError("The email provider rejected that request.")
        record = {"payload": payload, "account": account.email, "at": datetime.now(timezone.utc)}
        if mode == "unknown":
            raise EmailSendUnknownError()
        self._counter += 1
        mid = f"sent{self._counter}"
        self.sent.append({**record, "id": mid})
        if mode == "unknown_but_sent":
            raise EmailSendUnknownError()  # it went out, but the answer was lost
        if mode == "no_id":
            raise EmailSendUnknownError()
        return SendResult(message_id=mid, thread_id=payload.thread_id or f"t-{mid}")

    async def mailbox_counts(self, account) -> dict[str, int]:
        self.calls.append(("mailbox_counts", account.email))
        msgs = list(self.messages.values())
        mine = [m for m in msgs if m.sender and m.sender.email == account.email]
        inbox = [m for m in msgs if m not in mine]
        return {"all_mail": len(msgs), "inbox": len(inbox), "inbox_unread": sum(m.unread for m in inbox), "starred": sum(m.starred for m in msgs), "sent": len(mine),
                "drafts": len(self.provider_drafts)}

    async def find_sent(self, account, client_message_id) -> SendResult | None:
        self.calls.append(("find_sent", account.email, client_message_id))
        for s in self.sent:
            if s["payload"].client_message_id == client_message_id:
                return SendResult(message_id=s["id"])
        return None


def state_from(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


async def connect_account(client, fake: FakeProvider, email: str = "me@example.com", access: str = "read_write") -> dict:
    """Run the real authorize + callback flow against the fake provider. Returns the connected account (from the accounts list)."""
    fake.identity = AccountIdentity(email=email, name=email.split("@")[0].title())
    started = await client.get("/api/v1/email/oauth/gmail/authorize", params={"access": access})
    assert started.status_code == 200, started.text
    state = state_from(started.json()["authorization_url"])
    done = await client.get("/api/v1/email/oauth/gmail/callback", params={"code": "auth-code", "state": state}, follow_redirects=False)
    assert done.status_code == 302 and "connected=1" in done.headers["location"], done.headers.get("location")
    accounts = (await client.get("/api/v1/email/accounts")).json()["items"]
    return next(a for a in accounts if a["email"] == email)

"""Gmail provider: the ONLY module that knows Gmail's HTTP API and JSON shapes.

Scopes are the narrowest that cover the features: `gmail.readonly` (search, threads, attachments), `gmail.compose` (drafts and send),
plus `openid` and `userinfo.email` to learn which address was connected. A connection may be made read-only (no compose scope).

Error mapping (what the rest of the app relies on):
  401 -> one refresh-and-retry, then EmailReauthRequiredError        403 (scope) -> EmailScopeError          404 -> RecordNotFoundError
  429 -> EmailRateLimitedError                                       5xx / network (reads) -> EmailProviderUnavailableError
  SENDING: a definite 4xx answer = not sent (normal error). A timeout, a network error after the request left, or a 5xx = EmailSendUnknownError
  (it MAY have been sent): never retried by this class.
"""
import asyncio
import base64
import html
import re
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.core.errors import (EmailProviderUnavailableError, EmailRateLimitedError, EmailReauthRequiredError, EmailScopeError, EmailSendUnknownError,
                             RecordNotFoundError)
from app.mail.htmltext import clean_text, html_to_text, looks_like_html
from app.mail.mime import build_raw
from app.mail.providers.base import (AccountIdentity, AccountRef, AttachmentMeta, DraftPayload, EmailAddress, EmailProvider, Message, MessageSummary,
                                     OAuthTokens, ProviderDraft, SearchPage, SearchQuery, SendResult, Thread)
from app.mail.query import build_gmail_query

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
API = "https://gmail.googleapis.com/gmail/v1/users/me"

SCOPE_READ = "https://www.googleapis.com/auth/gmail.readonly"
SCOPE_COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
SCOPE_EMAIL = "https://www.googleapis.com/auth/userinfo.email"
BASE_SCOPES = ("openid", SCOPE_EMAIL)
SCOPES = {"read": (*BASE_SCOPES, SCOPE_READ), "read_write": (*BASE_SCOPES, SCOPE_READ, SCOPE_COMPOSE)}
META_HEADERS = ("From", "To", "Subject", "Date")
FETCH_CONCURRENCY = 8


class TokenSource(Protocol):
    async def access_token(self, account: AccountRef, *, force_refresh: bool = False) -> str: ...


def _b64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers", []) if "name" in h}


def _addresses(value: str | None) -> list[EmailAddress]:
    return [EmailAddress(email=addr.lower(), name=name or None) for name, addr in getaddresses([value or ""]) if "@" in addr]


def _date(value: str | None) -> datetime | None:
    try:
        d = parsedate_to_datetime(value) if value else None
        return d.astimezone(timezone.utc) if d and d.tzinfo else (d.replace(tzinfo=timezone.utc) if d else None)
    except (TypeError, ValueError):
        return None


def _walk(part: dict[str, Any]):
    yield part
    for child in part.get("parts", []) or []:
        yield from _walk(child)


def _charset(part: dict[str, Any]) -> str:
    ctype = _headers(part).get("content-type", "")
    m = re.search(r"charset=\"?([\w\-]+)", ctype, re.I)
    return m.group(1) if m else "utf-8"


def _decode(part: dict[str, Any]) -> str:
    data = part.get("body", {}).get("data")
    if not data:
        return ""
    try:
        return _b64(data).decode(_charset(part), errors="replace")
    except LookupError:
        return _b64(data).decode("utf-8", errors="replace")


def extract_body(payload: dict[str, Any]) -> str:
    """The readable text of a message. text/plain is preferred, but it is converted from HTML when it is really HTML source or only a
    stub ("view this email in your browser") next to a much longer HTML part, which is how marketing mail is built. Attachments are skipped."""
    plain, markup = [], []
    for part in _walk(payload):
        if part.get("filename"):
            continue
        mime = part.get("mimeType", "")
        if mime == "text/plain":
            plain.append(_decode(part))
        elif mime == "text/html":
            markup.append(_decode(part))
    plain_text = "\n".join(p for p in plain if p).strip()
    if plain_text and looks_like_html(plain_text):
        plain_text = html_to_text(plain_text)
    html_text = html_to_text("\n".join(markup)) if markup else ""
    if not plain_text:
        return html_text
    if html_text and len(plain_text) < 120 and len(html_text) > 3 * len(plain_text):
        return html_text
    return clean_text(plain_text)


def parse_attachments(message_id: str, payload: dict[str, Any]) -> list[AttachmentMeta]:
    out = []
    for part in _walk(payload):
        body = part.get("body", {})
        if part.get("filename") and body.get("attachmentId"):
            out.append(AttachmentMeta(id=body["attachmentId"], message_id=message_id, filename=part["filename"][:200],
                                      content_type=part.get("mimeType", "application/octet-stream"), size=int(body.get("size", 0))))
    return out


def parse_summary(raw: dict[str, Any]) -> MessageSummary:
    h = _headers(raw.get("payload", {}))
    labels = raw.get("labelIds", [])
    sender = _addresses(h.get("from"))
    return MessageSummary(
        id=raw["id"], thread_id=raw.get("threadId", raw["id"]), subject=h.get("subject", "")[:300], sender=sender[0] if sender else None,
        to=_addresses(h.get("to"))[:20], date=_date(h.get("date")) or (datetime.fromtimestamp(int(raw["internalDate"]) / 1000, timezone.utc) if raw.get("internalDate") else None),
        snippet=html.unescape(raw.get("snippet", ""))[:300], unread="UNREAD" in labels, starred="STARRED" in labels,
        has_attachments=bool(parse_attachments(raw["id"], raw.get("payload", {}))) or "has:attachment" in raw.get("_q", ""), labels=labels[:20])


def parse_message(raw: dict[str, Any], *, max_chars: int) -> Message:
    base = parse_summary(raw)
    payload = raw.get("payload", {})
    h = _headers(payload)
    body = extract_body(payload)
    attachments = parse_attachments(raw["id"], payload)
    return Message(**base.model_dump(exclude={"has_attachments"}), has_attachments=bool(attachments), cc=_addresses(h.get("cc"))[:20],
                   body_text=body[:max_chars], body_truncated=len(body) > max_chars, rfc822_message_id=h.get("message-id"), references=h.get("references"),
                   in_reply_to=h.get("in-reply-to"), list_unsubscribe="list-unsubscribe" in h, auth_results=h.get("authentication-results"), attachments=attachments)


class GmailProvider(EmailProvider):
    name = "gmail"

    def __init__(self, settings: Settings, http: httpx.AsyncClient, tokens: TokenSource) -> None:
        self._s = settings
        self._http = http
        self._tokens = tokens

    # ------------------------------------------------------------------ OAuth
    def authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str, access: Literal["read", "read_write"], login_hint: str | None = None,
                          extra_scopes: tuple[str, ...] = ()) -> str:
        """`extra_scopes`: other Google permissions on the same connection (Google Calendar). Previously granted scopes are NOT included automatically,
        so a connection only ever holds what this request asked for."""
        scopes = list(dict.fromkeys([*SCOPES[access], *extra_scopes]))
        params = {"client_id": self._s.google_oauth_client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(scopes),
                  "state": state, "code_challenge": code_challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
                  "include_granted_scopes": "false"}
        if login_hint:
            params["login_hint"] = login_hint
        return f"{AUTH_URL}?{urlencode(params)}"

    def _client_form(self, extra: dict[str, str]) -> dict[str, str]:
        secret = self._s.google_oauth_client_secret.get_secret_value() if self._s.google_oauth_client_secret else ""
        return {"client_id": self._s.google_oauth_client_id or "", "client_secret": secret, **extra}

    async def _token_call(self, form: dict[str, str]) -> dict[str, Any]:
        try:
            resp = await self._http.post(TOKEN_URL, data=self._client_form(form), timeout=self._s.email_http_timeout_seconds)
        except httpx.HTTPError as exc:
            raise EmailProviderUnavailableError() from exc
        data = self._json(resp)
        if resp.status_code >= 500:
            raise EmailProviderUnavailableError()
        if resp.status_code != 200:
            if data.get("error") in ("invalid_grant", "invalid_token"):
                raise EmailReauthRequiredError()
            raise EmailProviderUnavailableError("Google refused the sign-in request. Start connecting again.")
        return data

    @staticmethod
    def _json(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    @staticmethod
    def _tokens_from(data: dict[str, Any], previous_refresh: str | None = None) -> OAuthTokens:
        return OAuthTokens(access_token=data["access_token"], refresh_token=data.get("refresh_token") or previous_refresh,
                           expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in", 3600))), scopes=(data.get("scope") or "").split())

    async def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> tuple[OAuthTokens, AccountIdentity]:
        data = await self._token_call({"code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri, "code_verifier": code_verifier})
        tokens = self._tokens_from(data)
        try:
            resp = await self._http.get(USERINFO_URL, headers={"Authorization": f"Bearer {tokens.access_token}"}, timeout=self._s.email_http_timeout_seconds)
        except httpx.HTTPError as exc:
            raise EmailProviderUnavailableError() from exc
        info = self._json(resp)
        if resp.status_code != 200 or not info.get("email") or info.get("email_verified") is False:
            raise EmailProviderUnavailableError("Google did not confirm which account this is. Start connecting again.")
        return tokens, AccountIdentity(email=info["email"].lower(), name=info.get("name"))

    async def refresh(self, refresh_token: str) -> OAuthTokens:
        data = await self._token_call({"refresh_token": refresh_token, "grant_type": "refresh_token"})
        return self._tokens_from(data, previous_refresh=refresh_token)

    async def revoke(self, token: str) -> None:
        try:
            await self._http.post(REVOKE_URL, data={"token": token}, timeout=self._s.email_http_timeout_seconds)
        except httpx.HTTPError:
            pass  # best effort: the local credentials are deleted regardless

    # ------------------------------------------------------------------ requests
    async def _request(self, account: AccountRef, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None,
                       timeout: float | None = None, retries: int = 0, ambiguous_on_failure: bool = False) -> httpx.Response:
        """One authorised call. `retries` only for idempotent reads. `ambiguous_on_failure`: a failure after the request left may mean it took effect."""
        refreshed = False
        attempt = 0
        while True:
            token = await self._tokens.access_token(account, force_refresh=refreshed)
            try:
                resp = await self._http.request(method, f"{API}{path}", params=params, json=json, headers={"Authorization": f"Bearer {token}"},
                                                timeout=timeout or self._s.email_http_timeout_seconds)
            except httpx.HTTPError as exc:
                if ambiguous_on_failure:
                    raise EmailSendUnknownError() from exc
                if attempt < retries:
                    attempt += 1
                    await asyncio.sleep(0.2 * attempt)
                    continue
                raise EmailProviderUnavailableError() from exc
            if resp.status_code == 401:
                if not refreshed:
                    refreshed = True
                    continue
                raise EmailReauthRequiredError()
            if resp.status_code >= 500:
                if ambiguous_on_failure:
                    raise EmailSendUnknownError()
                if attempt < retries:
                    attempt += 1
                    await asyncio.sleep(0.2 * attempt)
                    continue
                raise EmailProviderUnavailableError()
            if resp.status_code == 429:
                raise EmailRateLimitedError()
            if resp.status_code == 403:
                reason = " ".join(str(e.get("reason", "")) for e in self._json(resp).get("error", {}).get("errors", []) if isinstance(e, dict)).lower()
                if "ratelimit" in reason or "quota" in reason:
                    raise EmailRateLimitedError()
                raise EmailScopeError()
            if resp.status_code == 404:
                raise RecordNotFoundError("That email was not found in this account.")
            if resp.status_code >= 400:
                raise EmailProviderUnavailableError("The email provider rejected that request.")
            return resp

    # ------------------------------------------------------------------ reading
    async def mailbox_counts(self, account: AccountRef) -> dict[str, int]:
        """Gmail's own totals (labels and profile): exact, cheap, and allowed by gmail.readonly. A label that cannot be read is simply left out."""
        async def label(name: str) -> dict[str, Any]:
            try:
                return self._json(await self._request(account, "GET", f"/labels/{name}", retries=1))
            except (EmailProviderUnavailableError, EmailRateLimitedError):
                return {}

        async def profile() -> dict[str, Any]:
            try:
                return self._json(await self._request(account, "GET", "/profile", retries=1))
            except (EmailProviderUnavailableError, EmailRateLimitedError):
                return {}
        inbox, starred, sent, drafts, prof = await asyncio.gather(label("INBOX"), label("STARRED"), label("SENT"), label("DRAFT"), profile())
        out: dict[str, int] = {}
        for key, value in (("all_mail", prof.get("messagesTotal")), ("inbox", inbox.get("messagesTotal")), ("inbox_unread", inbox.get("messagesUnread")),
                           ("starred", starred.get("messagesTotal")), ("sent", sent.get("messagesTotal")), ("drafts", drafts.get("messagesTotal"))):
            if isinstance(value, int):
                out[key] = value
        return out

    async def search(self, account: AccountRef, query: SearchQuery) -> SearchPage:
        q = build_gmail_query(query)
        params: dict[str, Any] = {"maxResults": query.page_size, **({"q": q} if q else {}), **({"pageToken": query.page_token} if query.page_token else {})}
        listing = self._json(await self._request(account, "GET", "/messages", params=params, retries=2))
        ids = [m["id"] for m in listing.get("messages", [])][:query.page_size]
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def one(mid: str) -> MessageSummary | None:
            async with gate:
                try:
                    raw = self._json(await self._request(account, "GET", f"/messages/{mid}", params={"format": "metadata", "metadataHeaders": list(META_HEADERS)}, retries=1))
                except RecordNotFoundError:
                    return None  # deleted between the listing and the fetch
                return parse_summary(raw) if raw.get("id") else None

        items = [m for m in await asyncio.gather(*(one(i) for i in ids)) if m is not None]
        return SearchPage(items=items, next_page_token=listing.get("nextPageToken"), estimated_total=listing.get("resultSizeEstimate"))

    async def get_message(self, account: AccountRef, message_id: str) -> Message:
        raw = self._json(await self._request(account, "GET", f"/messages/{message_id}", params={"format": "full"}, retries=2))
        if not raw.get("id"):
            raise RecordNotFoundError("That email was not found in this account.")
        return parse_message(raw, max_chars=self._s.email_body_max_chars)

    async def get_thread(self, account: AccountRef, thread_id: str, *, max_messages: int) -> Thread:
        raw = self._json(await self._request(account, "GET", f"/threads/{thread_id}", params={"format": "full"}, retries=2))
        messages = raw.get("messages", [])
        if not messages:
            raise RecordNotFoundError("That conversation was not found in this account.")
        truncated = len(messages) > max_messages
        kept = messages[-max_messages:]  # the newest are the most relevant
        return Thread(id=raw.get("id", thread_id), messages=[parse_message(m, max_chars=self._s.email_body_max_chars) for m in kept], truncated=truncated)

    async def list_attachments(self, account: AccountRef, message_id: str) -> list[AttachmentMeta]:
        raw = self._json(await self._request(account, "GET", f"/messages/{message_id}", params={"format": "full"}, retries=2))
        return parse_attachments(raw.get("id", message_id), raw.get("payload", {}))

    async def download_attachment(self, account: AccountRef, message_id: str, attachment_id: str, *, max_bytes: int) -> bytes:
        data = self._json(await self._request(account, "GET", f"/messages/{message_id}/attachments/{attachment_id}", retries=1))
        if int(data.get("size", 0)) > max_bytes:
            raise EmailProviderUnavailableError("That attachment is too large to read.")
        blob = _b64(data.get("data", ""))
        if len(blob) > max_bytes:
            raise EmailProviderUnavailableError("That attachment is too large to read.")
        return blob

    # ------------------------------------------------------------------ drafts and sending
    async def create_draft(self, account: AccountRef, payload: DraftPayload) -> ProviderDraft:
        raw, _ = build_raw(payload, sender=account.email)
        body: dict[str, Any] = {"message": {"raw": raw, **({"threadId": payload.thread_id} if payload.thread_id else {})}}
        data = self._json(await self._request(account, "POST", "/drafts", json=body))
        return ProviderDraft(id=data["id"], message_id=(data.get("message") or {}).get("id"))

    async def update_draft(self, account: AccountRef, draft_id: str, payload: DraftPayload) -> ProviderDraft:
        raw, _ = build_raw(payload, sender=account.email)
        body: dict[str, Any] = {"message": {"raw": raw, **({"threadId": payload.thread_id} if payload.thread_id else {})}}
        data = self._json(await self._request(account, "PUT", f"/drafts/{draft_id}", json=body))
        return ProviderDraft(id=data["id"], message_id=(data.get("message") or {}).get("id"))

    async def delete_draft(self, account: AccountRef, draft_id: str) -> None:
        try:
            await self._request(account, "DELETE", f"/drafts/{draft_id}")
        except RecordNotFoundError:
            return  # already gone: the goal (no draft) is met

    async def send(self, account: AccountRef, payload: DraftPayload) -> SendResult:
        raw, message_id = build_raw(payload, sender=account.email)
        body: dict[str, Any] = {"raw": raw, **({"threadId": payload.thread_id} if payload.thread_id else {})}
        # No retries, and any failure after the request left is "unknown": a blind retry could send the email twice.
        resp = await self._request(account, "POST", "/messages/send", json=body, timeout=self._s.email_send_timeout_seconds, ambiguous_on_failure=True)
        data = self._json(resp)
        if not data.get("id"):
            raise EmailSendUnknownError()  # a 2xx without a message id is not proof of sending
        return SendResult(message_id=data["id"], thread_id=data.get("threadId"))

    async def find_sent(self, account: AccountRef, client_message_id: str) -> SendResult | None:
        wanted = client_message_id.strip("<>")
        listing = self._json(await self._request(account, "GET", "/messages", params={"q": f"rfc822msgid:{wanted} in:sent", "maxResults": 1}, retries=2))
        found = listing.get("messages", [])
        return SendResult(message_id=found[0]["id"], thread_id=found[0].get("threadId")) if found else None

"""Email account management: OAuth connect, status, disconnect, and picking the right account for an operation.

Every connection belongs to one LifeOS user and every lookup is scoped by that user. Tokens never leave the OAuth/provider layer.
"""
from datetime import timedelta
from typing import Any, Literal

from bson import ObjectId

from app.core.config import Settings
from app.calendar.google import CALENDAR_SCOPES, calendar_access
from app.core.errors import (EmailAccountError, EmailNotConfiguredError, EmailOAuthStateError, EmailReauthRequiredError, EmailScopeError,
                             ProviderNotConnectedError, RecordNotFoundError)
from app.core.logging import audit
from app.mail import oauth
from app.mail.crypto import CredentialDecryptionError
from app.mail.providers.base import AccountRef
from app.mail.providers.registry import EmailProviderRegistry
from app.mail.repositories import ConnectionRepository, CredentialRepository, OAuthStateRepository
from app.schemas import mail as m
from app.services.refs import is_object_id
from app.utils.time import utcnow


class AccountService:
    def __init__(self, settings: Settings, connections: ConnectionRepository, credentials: CredentialRepository, states: OAuthStateRepository,
                 registry: EmailProviderRegistry) -> None:
        self._s = settings
        self._connections = connections
        self._credentials = credentials
        self._states = states
        self._registry = registry

    # ------------------------------------------------------------------ configuration
    def configured(self) -> bool:
        return bool(self._s.google_oauth_client_id and self._s.google_oauth_client_secret and oauth.redirect_uri_is_valid(self._s.google_oauth_redirect_uri))

    # ------------------------------------------------------------------ connect
    async def authorize(self, user_id: ObjectId, provider: str, *, access: Literal["read", "read_write"] = "read_write", return_to: str | None = None,
                        login_hint: str | None = None, calendar: Literal["read", "read_write"] | None = None) -> str:
        """`calendar`: also ask for Google Calendar permission on the same Google connection. Reconnecting an account that already uses Calendar keeps
        asking for it, so reconnecting mail never silently removes Calendar (and the reverse)."""
        if not self.configured():
            raise EmailNotConfiguredError()
        impl = self._registry.get(provider)
        if calendar is None and login_hint:
            existing = await self._connections.find_one(user_id, {"provider": provider, "email": login_hint.strip().lower()})
            if existing and existing.get("status") != "disconnected" and existing.get("calendar_enabled") is not False:
                kept = calendar_access(existing.get("scopes", []))
                calendar = kept if kept != "none" else None
        extra = CALENDAR_SCOPES[calendar] if calendar and provider == "gmail" else ()
        raw_state, state_hash = oauth.new_state()
        verifier, challenge = oauth.pkce_pair()
        await self._states.create(user_id=user_id, state_hash=state_hash, verifier=verifier, provider=provider, access=access,
                                  return_to=oauth.safe_return_to(return_to), expires_at=utcnow() + timedelta(seconds=self._s.email_oauth_state_ttl_seconds))
        audit("email_oauth_started", user_id=str(user_id), provider=provider, access=access)
        if extra:
            return impl.authorization_url(state=raw_state, code_challenge=challenge, redirect_uri=self._s.google_oauth_redirect_uri, access=access,
                                          login_hint=login_hint, extra_scopes=extra)
        return impl.authorization_url(state=raw_state, code_challenge=challenge, redirect_uri=self._s.google_oauth_redirect_uri, access=access, login_hint=login_hint)

    async def return_to_for(self, user_id: ObjectId, state: str | None) -> str | None:
        """Where the sign-in started (e.g. /calendar), read before the state is used up; None when unknown."""
        if not state:
            return None
        record = await self._states.peek(user_id, oauth.hash_state(state))
        return record.get("return_to") if record else None

    async def complete(self, user_id: ObjectId, provider: str, *, code: str, state: str) -> tuple[dict[str, Any], str]:
        """Finish the flow: validate the one-time state, exchange the code, store metadata + encrypted tokens. Returns (connection, return_to)."""
        record = await self._states.consume(user_id, oauth.hash_state(state))
        if record is None or record["provider"] != provider:
            audit("email_oauth_rejected", user_id=str(user_id), provider=provider, reason="bad_state")
            raise EmailOAuthStateError()
        impl = self._registry.get(provider)
        tokens, identity = await impl.exchange_code(code=code, code_verifier=record["verifier"], redirect_uri=self._s.google_oauth_redirect_uri)
        ref = AccountRef(connection_id="", user_id=str(user_id), email=identity.email, scopes=tokens.scopes)
        if "read" not in ref.capabilities:
            raise EmailScopeError("Reading your mail was not allowed, so there is nothing I can do with this account. Connect again and allow it.")
        existing = await self._connections.find_one(user_id, {"provider": provider, "email": identity.email})
        if existing is None and len(await self._connections.usable(user_id)) >= self._s.email_max_accounts:
            raise EmailAccountError(f"You can connect up to {self._s.email_max_accounts} email accounts. Disconnect one first.")
        if not tokens.refresh_token and existing is None:
            raise EmailScopeError("Google did not grant offline access, so the connection could not be kept. Connect again and accept all requested permissions.")
        doc = await self._connections.upsert(user_id, provider, identity.email, {
            "name": identity.name, "scopes": tokens.scopes, "access": "read_write" if "compose" in ref.capabilities else "read", "status": "active",
            "connected_at": utcnow(), "last_error": None, "disconnected_at": None, "calendar_enabled": calendar_access(tokens.scopes) != "none"})
        await self._credentials.store(user_id, doc["_id"], tokens)
        audit("email_account_connected", user_id=str(user_id), provider=provider, connection_id=str(doc["_id"]), access=doc["access"])
        return doc, record["return_to"]

    # ------------------------------------------------------------------ read / disconnect
    async def list_accounts(self, user_id: ObjectId) -> list[dict[str, Any]]:
        return await self._connections.usable(user_id)

    async def connection(self, user_id: ObjectId, connection_id: ObjectId) -> dict[str, Any] | None:
        """The connection record (owner-scoped) unless it was disconnected."""
        doc = await self._connections.get(user_id, connection_id)
        return None if doc is None or doc.get("status") == "disconnected" else doc

    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._connections.get(user_id, ObjectId(ref.strip())) if is_object_id(ref) else None
        if doc is None or doc.get("status") == "disconnected":
            raise RecordNotFoundError("That email account was not found.")
        return doc

    async def disconnect(self, user_id: ObjectId, ref: str) -> None:
        doc = await self.get(user_id, ref)
        try:  # revoke at the provider (best effort); the local credentials are removed whatever happens
            creds = await self._credentials.load(user_id, doc["_id"])
            if creds:
                await self._registry.get(doc["provider"]).revoke(creds["refresh_token"] or creds["access_token"])
        except (CredentialDecryptionError, Exception):  # noqa: BLE001
            pass
        await self._credentials.delete(user_id, doc["_id"])
        await self._connections.set(user_id, doc["_id"], {"status": "disconnected", "disconnected_at": utcnow()})
        audit("email_account_disconnected", user_id=str(user_id), connection_id=str(doc["_id"]))

    # ------------------------------------------------------------------ choosing an account for an operation
    @staticmethod
    def ref(doc: dict[str, Any]) -> AccountRef:
        return AccountRef(connection_id=str(doc["_id"]), user_id=str(doc["user_id"]), email=doc["email"], scopes=doc.get("scopes", []))

    async def resolve(self, user_id: ObjectId, hint: str | None = None, *, need: Literal["read", "compose"] = "read") -> AccountRef:
        usable = await self._connections.usable(user_id)
        if not usable:
            raise ProviderNotConnectedError("Email is not connected to your account. Connect Gmail in the Email workspace first.")
        chosen = usable
        if hint and hint.strip():
            wanted = hint.strip().lower()
            chosen = [d for d in usable if wanted == d["email"] or wanted in d["email"] or wanted == str(d["_id"])]
            if not chosen:
                raise EmailAccountError(f"None of your connected accounts matches '{hint[:60]}'. Connected: {', '.join(d['email'] for d in usable)}.")
        if len(chosen) > 1:
            raise EmailAccountError("You have several email accounts connected: " + ", ".join(d["email"] for d in chosen) + ". Tell me which one to use.")
        doc = chosen[0]
        if doc["status"] == "needs_reauth":
            raise EmailReauthRequiredError()
        ref = self.ref(doc)
        if need not in ref.capabilities:
            raise EmailScopeError("This account was connected read-only, so I cannot do that. Reconnect it with permission to compose and send." if need == "compose"
                                  else None)
        await self._connections.set(user_id, doc["_id"], {"last_used_at": utcnow()})
        return ref

    async def resolve_id(self, user_id: ObjectId, account_id: str | None, *, need: Literal["read", "compose"] = "read") -> AccountRef:
        """REST variant: an explicit account id (must be the caller's), or the only account when none is given."""
        if account_id:
            return await self.resolve(user_id, account_id, need=need)
        return await self.resolve(user_id, None, need=need)

    # ------------------------------------------------------------------ views
    @staticmethod
    def view(doc: dict[str, Any]) -> m.AccountOut:
        ref = AccountService.ref(doc)
        return m.AccountOut(id=str(doc["_id"]), provider=doc["provider"], email=doc["email"], name=doc.get("name"), status=doc["status"],
                            access=doc.get("access", "read"), capabilities=sorted(ref.capabilities), needs_reauth=doc["status"] == "needs_reauth",
                            connected_at=doc.get("connected_at"), last_used_at=doc.get("last_used_at"), last_error=doc.get("last_error"))

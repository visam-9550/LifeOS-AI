"""Access-token lifecycle: serve a valid token, refresh it before it expires, and mark the connection when authorisation is gone."""
import asyncio
from datetime import timedelta

from bson import ObjectId

from app.core.errors import EmailReauthRequiredError
from app.core.logging import audit
from app.mail.crypto import CredentialDecryptionError
from app.mail.providers.base import AccountRef
from app.mail.providers.registry import EmailProviderRegistry
from app.mail.repositories import ConnectionRepository, CredentialRepository
from app.utils.time import utcnow

EXPIRY_MARGIN = timedelta(seconds=60)


class TokenManager:
    def __init__(self, connections: ConnectionRepository, credentials: CredentialRepository, registry: EmailProviderRegistry) -> None:
        self._connections = connections
        self._credentials = credentials
        self._registry = registry
        self._locks: dict[str, asyncio.Lock] = {}

    async def mark_needs_reauth(self, user_id: ObjectId, connection_id: ObjectId, reason: str) -> None:
        await self._connections.set(user_id, connection_id, {"status": "needs_reauth", "last_error": reason})
        audit("email_reauth_required", user_id=str(user_id), connection_id=str(connection_id), reason=reason)

    async def access_token(self, account: AccountRef, *, force_refresh: bool = False) -> str:
        user_id, connection_id = ObjectId(account.user_id), ObjectId(account.connection_id)
        lock = self._locks.setdefault(account.connection_id, asyncio.Lock())  # concurrent calls share ONE refresh
        async with lock:
            try:
                creds = await self._credentials.load(user_id, connection_id)
            except CredentialDecryptionError:
                await self.mark_needs_reauth(user_id, connection_id, "credentials_unreadable")
                raise EmailReauthRequiredError() from None
            if creds is None:
                await self.mark_needs_reauth(user_id, connection_id, "credentials_missing")
                raise EmailReauthRequiredError()
            if not force_refresh and creds["expires_at"] - EXPIRY_MARGIN > utcnow():
                return creds["access_token"]
            if not creds["refresh_token"]:
                await self.mark_needs_reauth(user_id, connection_id, "no_refresh_token")
                raise EmailReauthRequiredError()
            provider = self._registry.get((await self._connections.get(user_id, connection_id) or {}).get("provider", "gmail"))
            try:
                fresh = await provider.refresh(creds["refresh_token"])
            except EmailReauthRequiredError:
                await self.mark_needs_reauth(user_id, connection_id, "authorization_revoked")
                raise
            await self._credentials.update_access(user_id, connection_id, fresh)
            audit("email_token_refreshed", user_id=str(user_id), connection_id=str(connection_id))
            return fresh.access_token

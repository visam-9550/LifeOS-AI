"""Persistence for email accounts and credentials.

`CredentialRepository` is deliberately separate and RESTRICTED: it is the only code that touches `email_credentials`, it stores tokens
encrypted, and it returns decrypted tokens only to the token manager. Ordinary repositories and API schemas never see a token.
"""
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.mail.crypto import CredentialDecryptionError, TokenCipher
from app.mail.providers.base import OAuthTokens
from app.repositories.owned import OwnedRepository
from app.utils.time import utcnow


class ConnectionRepository(OwnedRepository):
    """email_connections: account METADATA only (address, scopes, status). No secrets."""

    async def upsert(self, user_id: ObjectId, provider: str, email: str, fields: dict[str, Any]) -> dict[str, Any]:
        existing = await self.find_one(user_id, {"provider": provider, "email": email})
        if existing:
            await self.set(user_id, existing["_id"], fields)
            return await self.get(user_id, existing["_id"]) or existing
        doc = await self.insert(user_id, {"provider": provider, "email": email, **fields})
        if doc is None:  # a concurrent connect created it first
            existing = await self.find_one(user_id, {"provider": provider, "email": email})
            assert existing is not None
            await self.set(user_id, existing["_id"], fields)
            return await self.get(user_id, existing["_id"]) or existing
        return doc

    async def usable(self, user_id: ObjectId) -> list[dict[str, Any]]:
        return await self.list(user_id, {"status": {"$in": ["active", "needs_reauth"]}}, sort="created_at", direction=1, limit=20)


class CredentialRepository:
    def __init__(self, collection: Any, cipher: TokenCipher) -> None:
        self._col = collection
        self._cipher = cipher

    async def store(self, user_id: ObjectId, connection_id: ObjectId, tokens: OAuthTokens) -> None:
        now = utcnow()
        fields = {"access_enc": self._cipher.encrypt(tokens.access_token), "expires_at": tokens.expires_at, "scopes": tokens.scopes, "updated_at": now}
        if tokens.refresh_token:
            fields["refresh_enc"] = self._cipher.encrypt(tokens.refresh_token)
        try:
            await self._col.insert_one({"user_id": user_id, "connection_id": connection_id, "created_at": now, **fields})
        except DuplicateKeyError:
            await self._col.update_one({"user_id": user_id, "connection_id": connection_id}, {"$set": fields})

    async def load(self, user_id: ObjectId, connection_id: ObjectId) -> dict[str, Any] | None:
        """Decrypted tokens for the token manager. Raises CredentialDecryptionError if the key is gone."""
        doc = await self._col.find_one({"user_id": user_id, "connection_id": connection_id})
        if doc is None:
            return None
        return {"access_token": self._cipher.decrypt(doc["access_enc"]), "refresh_token": self._cipher.decrypt(doc["refresh_enc"]) if doc.get("refresh_enc") else None,
                "expires_at": doc["expires_at"], "scopes": doc.get("scopes", [])}

    async def update_access(self, user_id: ObjectId, connection_id: ObjectId, tokens: OAuthTokens) -> None:
        await self.store(user_id, connection_id, tokens)

    async def delete(self, user_id: ObjectId, connection_id: ObjectId) -> None:
        await self._col.delete_many({"user_id": user_id, "connection_id": connection_id})

    async def rotate_all(self) -> int:
        """Re-encrypt every stored token under the primary key (run after adding a new key in front of EMAIL_ENCRYPTION_KEYS)."""
        count = 0
        for doc in await self._col.find({}).to_list(length=None):
            fields: dict[str, Any] = {}
            for name in ("access_enc", "refresh_enc"):
                if doc.get(name):
                    try:
                        fields[name] = self._cipher.rotate(doc[name])
                    except CredentialDecryptionError:
                        fields = {}
                        break
            if fields:
                await self._col.update_one({"_id": doc["_id"]}, {"$set": fields})
                count += 1
        return count


class OAuthStateRepository:
    """One-time OAuth states. Only the hash is stored; consuming deletes the record atomically, so a state works exactly once."""

    def __init__(self, collection: Any) -> None:
        self._col = collection

    async def create(self, *, user_id: ObjectId, state_hash: str, verifier: str, provider: str, access: str, return_to: str, expires_at: datetime) -> None:
        await self._col.insert_one({"state_hash": state_hash, "user_id": user_id, "verifier": verifier, "provider": provider, "access": access,
                                    "return_to": return_to, "expires_at": expires_at, "created_at": utcnow()})

    async def peek(self, user_id: ObjectId, state_hash: str) -> dict[str, Any] | None:
        """The state record without consuming it (only this user's): used to send a failed sign-in back to the page that started it."""
        return await self._col.find_one({"state_hash": state_hash, "user_id": user_id})

    async def consume(self, user_id: ObjectId, state_hash: str) -> dict[str, Any] | None:
        """The state record if it exists, belongs to THIS user and has not expired; deleted either way so it cannot be replayed."""
        doc = await self._col.find_one({"state_hash": state_hash})
        if doc is None:
            return None
        deleted = await self._col.delete_one({"_id": doc["_id"]})
        if not deleted.deleted_count:
            return None  # a concurrent callback consumed it first
        if doc["user_id"] != user_id or doc["expires_at"] <= utcnow():
            return None
        return doc

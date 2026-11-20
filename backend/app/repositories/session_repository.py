from datetime import datetime

from bson import ObjectId

from app.core.database import Database
from app.models.user import Session
from app.utils.time import utcnow


class SessionRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.sessions

    async def create(self, user_id: ObjectId, token_hash: str, expires_at: datetime, remember: bool,
                     user_agent: str | None) -> Session:
        now = utcnow()
        doc = {"user_id": user_id, "token_hash": token_hash, "remember": remember, "user_agent": (user_agent or "")[:200],
               "created_at": now, "last_used_at": now, "expires_at": expires_at, "revoked_at": None}
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        return Session.model_validate(doc)

    async def get_active(self, session_id: ObjectId) -> Session | None:
        doc = await self._col.find_one({"_id": session_id, "revoked_at": None, "expires_at": {"$gt": utcnow()}})
        return Session.model_validate(doc) if doc else None

    async def get_active_by_token_hash(self, token_hash: str) -> Session | None:
        doc = await self._col.find_one({"token_hash": token_hash, "revoked_at": None, "expires_at": {"$gt": utcnow()}})
        return Session.model_validate(doc) if doc else None

    async def rotate(self, old_hash: str, new_hash: str, expires_at: datetime) -> Session | None:
        """Swap the refresh token hash. Matching on the old hash makes concurrent reuse fail."""
        result = await self._col.update_one(
            {"token_hash": old_hash, "revoked_at": None, "expires_at": {"$gt": utcnow()}},
            {"$set": {"token_hash": new_hash, "last_used_at": utcnow(), "expires_at": expires_at}})
        if result.matched_count != 1:
            return None
        return await self.get_active_by_token_hash(new_hash)

    async def revoke(self, session_id: ObjectId) -> None:
        await self._col.update_one({"_id": session_id}, {"$set": {"revoked_at": utcnow()}})

    async def revoke_by_token_hash(self, token_hash: str) -> None:
        await self._col.update_one({"token_hash": token_hash}, {"$set": {"revoked_at": utcnow()}})

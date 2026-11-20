"""Pending confirmations. Confirmation is a single atomic compare-and-set bound to user, execution and plan hash."""
from datetime import datetime

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.execution import PendingConfirmation
from app.utils.time import utcnow


class ConfirmationRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.pending_confirmations

    async def create(self, user_id: ObjectId, execution_id: ObjectId, plan_hash: str,
                     expires_at: datetime) -> PendingConfirmation:
        doc = {"user_id": user_id, "execution_id": execution_id, "plan_hash": plan_hash, "status": "pending",
               "expires_at": expires_at, "created_at": utcnow(), "confirmed_at": None}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            existing = await self.get(user_id, execution_id)
            if existing:
                return existing
            raise
        return PendingConfirmation.model_validate(doc)

    async def get(self, user_id: ObjectId, execution_id: ObjectId) -> PendingConfirmation | None:
        doc = await self._col.find_one({"user_id": user_id, "execution_id": execution_id})
        return PendingConfirmation.model_validate(doc) if doc else None

    async def confirm(self, user_id: ObjectId, execution_id: ObjectId, plan_hash: str, now: datetime) -> bool:
        """True only for the single caller that moves a live, matching, unexpired confirmation pending -> confirmed."""
        result = await self._col.update_one(
            {"user_id": user_id, "execution_id": execution_id, "status": "pending", "plan_hash": plan_hash,
             "expires_at": {"$gt": now}},
            {"$set": {"status": "confirmed", "confirmed_at": now}})
        return result.matched_count == 1

    async def close(self, user_id: ObjectId, execution_id: ObjectId, status: str) -> bool:
        """pending -> cancelled | expired."""
        result = await self._col.update_one({"user_id": user_id, "execution_id": execution_id, "status": "pending"},
                                            {"$set": {"status": status}})
        return result.matched_count == 1

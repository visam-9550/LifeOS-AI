"""Memory persistence. Every query includes user_id and excludes soft-deleted memories."""
from datetime import datetime
from typing import Any

from bson import ObjectId

from app.core.database import Database
from app.models.memory import Memory
from app.services.refs import contains_pattern
from app.utils.time import utcnow

MAX_ACTIVE_SCAN = 500


class MemoryRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.memories

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Memory:
        now = utcnow()
        doc = {"user_id": user_id, "created_at": now, "updated_at": now, "deleted_at": None, "purge_at": None,
               "history": [{"at": now, "action": "created"}], **fields}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return Memory.model_validate(doc)

    async def get(self, user_id: ObjectId, memory_id: ObjectId) -> Memory | None:
        doc = await self._col.find_one({"_id": memory_id, "user_id": user_id, "deleted_at": None})
        return Memory.model_validate(doc) if doc else None

    async def active(self, user_id: ObjectId, *, category: str | None = None) -> list[Memory]:
        query: dict[str, Any] = {"user_id": user_id, "deleted_at": None}
        if category:
            query["category"] = category
        docs = await self._col.find(query).sort("_id", -1).limit(MAX_ACTIVE_SCAN).to_list(length=MAX_ACTIVE_SCAN)
        return [Memory.model_validate(d) for d in docs]

    async def find_by_text(self, user_id: ObjectId, text: str, limit: int = 6) -> list[Memory]:
        docs = await self._col.find({"user_id": user_id, "deleted_at": None, "content": contains_pattern(text)}) \
            .sort("_id", -1).limit(limit).to_list(length=limit)
        return [Memory.model_validate(d) for d in docs]

    async def count_active(self, user_id: ObjectId) -> int:
        return await self._col.count_documents({"user_id": user_id, "deleted_at": None})

    async def update(self, user_id: ObjectId, memory_id: ObjectId, changes: dict[str, Any], previous: Memory) -> Memory | None:
        now = utcnow()
        entry = {"at": now, "action": "updated", "previous_content": previous.content, "previous_category": previous.category}
        result = await self._col.update_one({"_id": memory_id, "user_id": user_id, "deleted_at": None},
                                            {"$set": {**changes, "updated_at": now}, "$push": {"history": entry}})
        return await self.get(user_id, memory_id) if result.matched_count else None

    async def soft_delete(self, user_id: ObjectId, memory_id: ObjectId, purge_at: datetime) -> bool:
        now = utcnow()
        result = await self._col.update_one({"_id": memory_id, "user_id": user_id, "deleted_at": None},
                                            {"$set": {"deleted_at": now, "purge_at": purge_at, "updated_at": now}})
        return result.matched_count == 1

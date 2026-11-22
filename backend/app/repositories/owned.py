"""Generic repository for user-owned documents. EVERY query is scoped by user_id here, so callers cannot forget it.

Documents are plain dicts (Module 4 records are schema-validated at the service/API edge).
"""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.utils.time import utcnow


class OwnedRepository:
    def __init__(self, collection: Any) -> None:
        self._col = collection

    async def insert(self, user_id: ObjectId, fields: dict[str, Any]) -> dict[str, Any] | None:
        """None when a unique index rejects the document (callers decide what that means)."""
        now = utcnow()
        doc = {"created_at": now, "updated_at": now, **fields, "user_id": user_id}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            return None
        return doc

    async def get(self, user_id: ObjectId, doc_id: ObjectId, **extra: Any) -> dict[str, Any] | None:
        return await self._col.find_one({"_id": doc_id, "user_id": user_id, **extra})

    async def find_one(self, user_id: ObjectId, query: dict[str, Any] | None = None, *, newest: bool = False) -> dict[str, Any] | None:
        flt = {**(query or {}), "user_id": user_id}
        if not newest:
            return await self._col.find_one(flt)
        docs = await self._col.find(flt).sort("_id", -1).limit(1).to_list(length=1)
        return docs[0] if docs else None

    async def list(self, user_id: ObjectId, query: dict[str, Any] | None = None, *, sort: str = "_id", direction: int = -1,
                   limit: int = 50, skip: int = 0) -> list[dict[str, Any]]:
        cursor = self._col.find({**(query or {}), "user_id": user_id}).sort(sort, direction)
        if skip:
            cursor = cursor.skip(skip)
        return await cursor.limit(limit).to_list(length=limit)

    async def count(self, user_id: ObjectId, query: dict[str, Any] | None = None) -> int:
        return await self._col.count_documents({**(query or {}), "user_id": user_id})

    async def set(self, user_id: ObjectId, doc_id: ObjectId, fields: dict[str, Any], *, expect: dict[str, Any] | None = None) -> bool:
        """Compare-and-set: `expect` fields must still match. False means nothing matched (missing, not yours, or changed)."""
        result = await self._col.update_one({"_id": doc_id, "user_id": user_id, **(expect or {})},
                                            {"$set": {**fields, "updated_at": utcnow()}})
        return bool(result.matched_count)

    async def delete(self, user_id: ObjectId, doc_id: ObjectId) -> bool:
        return bool((await self._col.delete_one({"_id": doc_id, "user_id": user_id})).deleted_count)

    async def delete_where(self, user_id: ObjectId, query: dict[str, Any]) -> int:
        return (await self._col.delete_many({**query, "user_id": user_id})).deleted_count

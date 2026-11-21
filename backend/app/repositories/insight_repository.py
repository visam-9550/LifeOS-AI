"""Insight persistence. Every query includes user_id."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.insights import Insight
from app.utils.time import utcnow


class InsightRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.financial_insights

    async def upsert(self, user_id: ObjectId, key: str, fields: dict[str, Any]) -> Insight:
        """Create the insight or refresh it. A changed data hash resets the stored explanation; a dismissal is kept only while
        the underlying data is unchanged (new facts deserve a fresh look)."""
        now = utcnow()
        for _ in range(2):  # the second pass covers losing an insert race to an identical concurrent request
            existing = await self._col.find_one({"user_id": user_id, "key": key})
            if existing:
                changed = existing["data_hash"] != fields["data_hash"]
                update = {**fields, "updated_at": now}
                if changed:
                    update.update(explanation=None, explanation_source="deterministic", explain_failed=False, dismissed=False)
                await self._col.update_one({"_id": existing["_id"], "user_id": user_id}, {"$set": update})
                return Insight.model_validate(await self._col.find_one({"_id": existing["_id"], "user_id": user_id}))
            doc = {"user_id": user_id, "key": key, "explanation": None, "explanation_source": "deterministic", "explain_failed": False, "dismissed": False,
                   "created_at": now, "updated_at": now, **fields}
            try:
                doc["_id"] = (await self._col.insert_one(doc)).inserted_id
                return Insight.model_validate(doc)
            except DuplicateKeyError:
                continue
        raise RuntimeError("could not store insight")

    async def get(self, user_id: ObjectId, insight_id: ObjectId) -> Insight | None:
        doc = await self._col.find_one({"_id": insight_id, "user_id": user_id})
        return Insight.model_validate(doc) if doc else None

    async def set_explanation(self, user_id: ObjectId, insight_id: ObjectId, text: str | None) -> None:
        """Store an accepted explanation, or (text=None) record that the attempt was rejected."""
        fields = {"explanation": text, "explanation_source": "llm", "explain_failed": False} if text else {"explain_failed": True}
        await self._col.update_one({"_id": insight_id, "user_id": user_id}, {"$set": {**fields, "updated_at": utcnow()}})

    async def dismiss(self, user_id: ObjectId, insight_id: ObjectId) -> bool:
        result = await self._col.update_one({"_id": insight_id, "user_id": user_id},
                                            {"$set": {"dismissed": True, "updated_at": utcnow()}})
        return result.matched_count == 1

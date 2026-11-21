"""User-defined categories and learned categorization rules. Every query includes user_id."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.finance import CategoryRule, UserCategory
from app.utils.time import utcnow


class CategoryRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.financial_categories

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> UserCategory | None:
        """None if the user already has a category with this slug."""
        now = utcnow()
        doc = {"user_id": user_id, "created_at": now, "updated_at": now, **fields}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            return None
        return UserCategory.model_validate(doc)

    async def all(self, user_id: ObjectId) -> list[UserCategory]:
        docs = await self._col.find({"user_id": user_id}).sort("slug", 1).limit(500).to_list(length=500)
        return [UserCategory.model_validate(d) for d in docs]

    async def get(self, user_id: ObjectId, slug: str) -> UserCategory | None:
        doc = await self._col.find_one({"user_id": user_id, "slug": slug})
        return UserCategory.model_validate(doc) if doc else None

    async def rename(self, user_id: ObjectId, slug: str, name: str) -> UserCategory | None:
        result = await self._col.update_one({"user_id": user_id, "slug": slug}, {"$set": {"name": name, "updated_at": utcnow()}})
        return await self.get(user_id, slug) if result.matched_count else None

    async def delete(self, user_id: ObjectId, slug: str) -> bool:
        return (await self._col.delete_one({"user_id": user_id, "slug": slug})).deleted_count == 1


class CategoryRuleRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.category_rules

    async def upsert(self, user_id: ObjectId, pattern_key: str, category: str, subcategory: str | None) -> CategoryRule:
        now = utcnow()
        for _ in range(2):  # the second pass covers losing an insert race to a concurrent identical correction
            existing = await self._col.find_one({"user_id": user_id, "pattern_key": pattern_key})
            if existing:
                await self._col.update_one({"_id": existing["_id"], "user_id": user_id},
                                           {"$set": {"category": category, "subcategory": subcategory, "updated_at": now},
                                            "$inc": {"hits": 1}})
                return CategoryRule.model_validate(await self._col.find_one({"_id": existing["_id"], "user_id": user_id}))
            doc = {"user_id": user_id, "pattern_key": pattern_key, "category": category, "subcategory": subcategory,
                   "hits": 1, "created_at": now, "updated_at": now}
            try:
                doc["_id"] = (await self._col.insert_one(doc)).inserted_id
                return CategoryRule.model_validate(doc)
            except DuplicateKeyError:
                continue
        raise RuntimeError("could not store category rule")

    async def all(self, user_id: ObjectId) -> list[CategoryRule]:
        docs = await self._col.find({"user_id": user_id}).sort("_id", -1).limit(1000).to_list(length=1000)
        return [CategoryRule.model_validate(d) for d in docs]

    async def delete(self, user_id: ObjectId, rule_id: ObjectId) -> bool:
        return (await self._col.delete_one({"_id": rule_id, "user_id": user_id})).deleted_count == 1

    async def delete_for_category(self, user_id: ObjectId, slug: str) -> None:
        await self._col.delete_many({"user_id": user_id, "category": slug})

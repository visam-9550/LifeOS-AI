"""Finance persistence. Decimals are converted to Decimal128 at this boundary; every query includes user_id."""
import logging
from decimal import Decimal
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.finance import Budget, SavingsGoal, Transaction
from app.services.refs import contains_pattern
from app.utils.money import to_db
from app.utils.time import utcnow

logger = logging.getLogger("lifeos.finance")
MAX_SCAN = 10_000  # upper bound on documents summed in Python for one report/budget check


def _encode(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: to_db(v) if isinstance(v, Decimal) else v for k, v in fields.items()}


class TransactionRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.financial_transactions

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Transaction:
        now = utcnow()
        doc = {"user_id": user_id, "created_at": now, "updated_at": now, "deleted_at": None, "revisions": [],
               "import_key": None, "attachments": [], **_encode(fields)}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return Transaction.model_validate(doc)

    async def get(self, user_id: ObjectId, tx_id: ObjectId, *, include_deleted: bool = False) -> Transaction | None:
        query: dict[str, Any] = {"_id": tx_id, "user_id": user_id}
        if not include_deleted:
            query["deleted_at"] = None
        doc = await self._col.find_one(query)
        return Transaction.model_validate(doc) if doc else None

    async def find_by_text(self, user_id: ObjectId, text: str, *, limit: int = 6) -> list[Transaction]:
        base: dict[str, Any] = {"user_id": user_id, "deleted_at": None}
        docs = await self._col.find({**base, "description": contains_pattern(text)}).sort("_id", -1).limit(limit) \
            .to_list(length=limit)
        if not docs:  # fall back to the category name
            docs = await self._col.find({**base, "category": " ".join(text.lower().split())}).sort("_id", -1) \
                .limit(limit).to_list(length=limit)
        return [Transaction.model_validate(d) for d in docs]

    def _query(self, user_id: ObjectId, *, type: str | None, category: str | None, start: str | None,
               end: str | None, currency: str | None = None, subcategory: str | None = None) -> dict[str, Any]:
        query: dict[str, Any] = {"user_id": user_id, "deleted_at": None}
        if type and type != "all":
            query["type"] = type
        if category:
            query["category"] = category
        if subcategory:
            query["subcategory"] = subcategory
        if currency:
            query["currency"] = currency
        window: dict[str, Any] = {}
        if start:
            window["$gte"] = start
        if end:
            window["$lte"] = end
        if window:
            query["occurred_on"] = window
        return query

    async def search(self, user_id: ObjectId, *, type: str | None = None, category: str | None = None,
                     start: str | None = None, end: str | None = None, currency: str | None = None,
                     limit: int) -> list[Transaction]:
        docs = await self._col.find(self._query(user_id, type=type, category=category, start=start, end=end,
                                                currency=currency)).sort("occurred_on", -1).limit(limit).to_list(length=limit)
        return [Transaction.model_validate(d) for d in docs]

    async def scan(self, user_id: ObjectId, *, type: str | None = None, category: str | None = None,
                   start: str | None = None, end: str | None = None, currency: str | None = None,
                   include_pending: bool = False, subcategory: str | None = None) -> tuple[list[Transaction], bool]:
        """Every matching record for exact aggregation in Python Decimals, bounded by MAX_SCAN.
        Returns (rows, truncated): `truncated` is True when more records matched than were read, so callers can say so
        instead of silently under-counting. Pending (not yet posted) transactions are excluded unless asked for."""
        query = self._query(user_id, type=type, category=category, start=start, end=end, currency=currency,
                            subcategory=subcategory)
        if not include_pending:
            query["status"] = {"$ne": "pending"}  # documents stored before status existed have no field: they count as posted
        docs = await self._col.find(query).sort("occurred_on", -1).limit(MAX_SCAN + 1).to_list(length=MAX_SCAN + 1)
        truncated = len(docs) > MAX_SCAN
        return [Transaction.model_validate(d) for d in docs[:MAX_SCAN]], truncated

    async def all_in_range(self, user_id: ObjectId, *, type: str | None = None, category: str | None = None,
                           start: str | None = None, end: str | None = None, currency: str | None = None) -> list[Transaction]:
        """Posted records in range (bounded by MAX_SCAN). Logs a warning if the bound was hit."""
        rows, truncated = await self.scan(user_id, type=type, category=category, start=start, end=end, currency=currency)
        if truncated:
            logger.warning("finance scan truncated at %d rows", MAX_SCAN)
        return rows

    async def earliest_date(self, user_id: ObjectId) -> str | None:
        """The oldest live transaction date the user has, or None if they have recorded nothing at all."""
        docs = await self._col.find({"user_id": user_id, "deleted_at": None}).sort("occurred_on", 1).limit(1).to_list(length=1)
        return docs[0]["occurred_on"] if docs else None

    async def find_by_import_key(self, user_id: ObjectId, import_key: str) -> Transaction | None:
        doc = await self._col.find_one({"user_id": user_id, "import_key": import_key})
        return Transaction.model_validate(doc) if doc else None

    async def rollback_import(self, user_id: ObjectId, statement_id: str) -> int:
        """Soft-delete every live transaction created by a statement import and free its import keys so the rows could be
        imported again. Returns how many transactions were rolled back. Nothing is hard-deleted."""
        now = utcnow()
        result = await self._col.update_many(
            {"user_id": user_id, "source.statement_id": statement_id, "deleted_at": None},
            {"$set": {"deleted_at": now, "updated_at": now, "import_key": None}})
        return result.matched_count

    async def count_using_category(self, user_id: ObjectId, slug: str) -> int:
        """Live transactions that use `slug` as their category or subcategory."""
        base = {"user_id": user_id, "deleted_at": None}
        return (await self._col.count_documents({**base, "category": slug})
                + await self._col.count_documents({**base, "subcategory": slug}))

    async def near(self, user_id: ObjectId, *, type: str, currency: str, start: str, end: str) -> list[Transaction]:
        """Same type/currency within a date window (candidates for duplicate detection; amounts compared by the caller)."""
        docs = await self._col.find(self._query(user_id, type=type, category=None, start=start, end=end,
                                                currency=currency)).limit(200).to_list(length=200)
        return [Transaction.model_validate(d) for d in docs]

    async def update(self, user_id: ObjectId, current: Transaction, changes: dict[str, Any]) -> Transaction | None:
        now = utcnow()
        snapshot = {"at": now, "amount": str(current.amount), "currency": current.currency, "category": current.category,
                    "description": current.description, "occurred_on": current.occurred_on}
        result = await self._col.update_one({"_id": current.id, "user_id": user_id, "deleted_at": None},
                                            {"$set": {**_encode(changes), "updated_at": now}, "$push": {"revisions": snapshot}})
        return await self.get(user_id, current.id) if result.matched_count else None

    async def soft_delete(self, user_id: ObjectId, tx_id: ObjectId) -> bool:
        now = utcnow()
        result = await self._col.update_one({"_id": tx_id, "user_id": user_id, "deleted_at": None},
                                            {"$set": {"deleted_at": now, "updated_at": now}})
        return result.matched_count == 1


class BudgetRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.budgets

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Budget | None:
        """None if a budget for the same category/currency/period already exists."""
        now = utcnow()
        doc = {"user_id": user_id, "created_at": now, "updated_at": now, "active": True, **_encode(fields)}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            return None
        return Budget.model_validate(doc)

    async def find(self, user_id: ObjectId, *, category: str | None, period: str | None, currency: str | None = None,
                   include_inactive: bool = True) -> list[Budget]:
        query: dict[str, Any] = {"user_id": user_id}
        for key, value in (("category", category), ("period", period), ("currency", currency)):
            if value:
                query[key] = value
        if not include_inactive:
            query["active"] = {"$ne": False}  # budgets stored before the flag existed are active
        docs = await self._col.find(query).sort("category", 1).limit(100).to_list(length=100)
        return [Budget.model_validate(d) for d in docs]

    async def get(self, user_id: ObjectId, budget_id: ObjectId) -> Budget | None:
        doc = await self._col.find_one({"_id": budget_id, "user_id": user_id})
        return Budget.model_validate(doc) if doc else None

    async def patch(self, user_id: ObjectId, budget_id: ObjectId, fields: dict[str, Any]) -> Budget | None:
        result = await self._col.update_one({"_id": budget_id, "user_id": user_id},
                                            {"$set": {**_encode(fields), "updated_at": utcnow()}})
        return await self.get(user_id, budget_id) if result.matched_count else None


class SavingsGoalRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.savings_goals

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> SavingsGoal:
        now = utcnow()
        doc = {"user_id": user_id, "status": "active", "contributions": [], "completed_at": None, "created_at": now,
               "updated_at": now, **_encode(fields)}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return SavingsGoal.model_validate(doc)

    async def get(self, user_id: ObjectId, goal_id: ObjectId) -> SavingsGoal | None:
        doc = await self._col.find_one({"_id": goal_id, "user_id": user_id})
        return SavingsGoal.model_validate(doc) if doc else None

    async def all_for_user(self, user_id: ObjectId, *, include_inactive: bool = False) -> list[SavingsGoal]:
        query: dict[str, Any] = {"user_id": user_id}
        if not include_inactive:
            query["status"] = {"$nin": ["completed", "cancelled"]}  # goals stored before the field existed are active
        docs = await self._col.find(query).sort("_id", -1).limit(100).to_list(length=100)
        return [SavingsGoal.model_validate(d) for d in docs]

    async def patch(self, user_id: ObjectId, goal_id: ObjectId, fields: dict[str, Any]) -> SavingsGoal | None:
        result = await self._col.update_one({"_id": goal_id, "user_id": user_id},
                                            {"$set": {**_encode(fields), "updated_at": utcnow()}})
        return await self.get(user_id, goal_id) if result.matched_count else None

    async def add_contribution(self, user_id: ObjectId, goal_id: ObjectId, entry: dict[str, Any]) -> SavingsGoal | None:
        """Append atomically so two simultaneous contributions are both kept (no read-modify-write)."""
        result = await self._col.update_one({"_id": goal_id, "user_id": user_id, "status": "active"},
                                            {"$push": {"contributions": entry}, "$set": {"updated_at": utcnow()}})
        return await self.get(user_id, goal_id) if result.matched_count else None

"""Statement and import-job persistence. Every query includes user_id; status changes are compare-and-set."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.statements import ImportJob, Statement
from app.utils.time import utcnow

ACTIVE_FOR_DUPLICATE_CHECK = ["uploaded", "extracted", "in_review", "importing", "imported", "import_failed"]


class StatementRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.financial_statements

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Statement:
        now = utcnow()
        doc = {"user_id": user_id, "status": "uploaded", "parser": None, "row_counts": {}, "warnings": [], "error": None,
               "created_at": now, "updated_at": now, **fields}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return Statement.model_validate(doc)

    async def get(self, user_id: ObjectId, statement_id: ObjectId) -> Statement | None:
        doc = await self._col.find_one({"_id": statement_id, "user_id": user_id})
        return Statement.model_validate(doc) if doc else None

    async def find_by_hash(self, user_id: ObjectId, sha256: str) -> Statement | None:
        doc = await self._col.find_one({"user_id": user_id, "sha256": sha256, "status": {"$in": ACTIVE_FOR_DUPLICATE_CHECK}})
        return Statement.model_validate(doc) if doc else None

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int) -> tuple[list[Statement], int]:
        total = await self._col.count_documents({"user_id": user_id})
        docs = await self._col.find({"user_id": user_id}).sort("_id", -1).skip((page - 1) * page_size).limit(page_size) \
            .to_list(length=page_size)
        return [Statement.model_validate(d) for d in docs], total

    async def transition(self, user_id: ObjectId, statement_id: ObjectId, from_states: list[str], to_state: str,
                         extra: dict[str, Any] | None = None) -> bool:
        """Atomic: True only for the one caller that finds the statement in one of `from_states`."""
        result = await self._col.update_one(
            {"_id": statement_id, "user_id": user_id, "status": {"$in": from_states}},
            {"$set": {**(extra or {}), "status": to_state, "updated_at": utcnow()}})
        return result.matched_count == 1

    async def set_fields(self, user_id: ObjectId, statement_id: ObjectId, fields: dict[str, Any]) -> None:
        await self._col.update_one({"_id": statement_id, "user_id": user_id}, {"$set": {**fields, "updated_at": utcnow()}})

    async def delete(self, user_id: ObjectId, statement_id: ObjectId) -> bool:
        return (await self._col.delete_one({"_id": statement_id, "user_id": user_id})).deleted_count == 1


class ImportJobRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.statement_import_jobs

    async def create(self, user_id: ObjectId, statement_id: ObjectId, rows: dict[str, dict[str, Any]]) -> tuple[ImportJob, bool]:
        """(job, created). Returns the existing job if one is already stored for this statement."""
        now = utcnow()
        doc = {"user_id": user_id, "statement_id": statement_id, "rows": rows, "row_count": len(rows), "created_at": now,
               "updated_at": now}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            existing = await self.get_by_statement(user_id, statement_id)
            if existing:
                return existing, False
            raise
        return ImportJob.model_validate(doc), True

    async def get_by_statement(self, user_id: ObjectId, statement_id: ObjectId) -> ImportJob | None:
        doc = await self._col.find_one({"user_id": user_id, "statement_id": statement_id})
        return ImportJob.model_validate(doc) if doc else None

    async def set_row(self, user_id: ObjectId, job_id: ObjectId, index: int, row: dict[str, Any]) -> bool:
        """Replace one row unless it has already been imported (an imported row can never be edited back)."""
        result = await self._col.update_one(
            {"_id": job_id, "user_id": user_id, f"rows.{index}.status": {"$ne": "imported"}},
            {"$set": {f"rows.{index}": row, "updated_at": utcnow()}})
        return result.matched_count == 1

    async def set_row_fields(self, user_id: ObjectId, job_id: ObjectId, updates: dict[int, dict[str, Any]]) -> None:
        """Set individual fields on several rows in one write."""
        fields = {f"rows.{i}.{k}": v for i, changes in updates.items() for k, v in changes.items()}
        if fields:
            await self._col.update_one({"_id": job_id, "user_id": user_id}, {"$set": {**fields, "updated_at": utcnow()}})

    async def delete_for_statement(self, user_id: ObjectId, statement_id: ObjectId) -> None:
        await self._col.delete_many({"user_id": user_id, "statement_id": statement_id})

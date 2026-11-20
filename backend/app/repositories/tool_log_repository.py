"""Tool-level execution log. The unique (user, execution, step) key is the duplicate-operation guard."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.execution import ToolLog
from app.utils.time import utcnow


class ToolLogRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.tool_execution_logs

    async def claim(self, user_id: ObjectId, execution_id: ObjectId, step_id: str, tool_name: str,
                    input_digest: str) -> tuple[bool, ToolLog]:
        """Insert a `started` row. (True, row) if this caller owns the step; (False, existing) if already claimed."""
        doc: dict[str, Any] = {"user_id": user_id, "execution_id": execution_id, "step_id": step_id,
                               "tool_name": tool_name, "status": "started", "input_digest": input_digest, "attempts": 0,
                               "latency_ms": None, "output": None, "error_code": None, "error_message": None,
                               "created_at": utcnow(), "completed_at": None}
        try:
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:
            existing = await self._col.find_one({"user_id": user_id, "execution_id": execution_id, "step_id": step_id})
            if existing:
                return False, ToolLog.model_validate(existing)
            raise
        return True, ToolLog.model_validate(doc)

    async def complete(self, log_id: ObjectId, user_id: ObjectId, *, status: str, attempts: int, latency_ms: int,
                       output: dict[str, Any] | None = None, error_code: str | None = None,
                       error_message: str | None = None) -> None:
        await self._col.update_one({"_id": log_id, "user_id": user_id}, {"$set": {
            "status": status, "attempts": attempts, "latency_ms": latency_ms, "output": output,
            "error_code": error_code, "error_message": error_message, "completed_at": utcnow()}})

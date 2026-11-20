"""Task and reminder persistence. Every query includes user_id; user text is escaped before use in a pattern."""
from datetime import datetime
from typing import Any

from bson import ObjectId

from app.core.database import Database
from app.models.planner import Reminder, Task
from app.services.refs import contains_pattern
from app.utils.time import utcnow


class TaskRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.tasks

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Task:
        now = utcnow()
        doc = {"user_id": user_id, "status": "open", "created_at": now, "updated_at": now, "completed_at": None,
               "history": [{"at": now, "action": "created"}], **fields}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return Task.model_validate(doc)

    async def get(self, user_id: ObjectId, task_id: ObjectId) -> Task | None:
        doc = await self._col.find_one({"_id": task_id, "user_id": user_id})
        return Task.model_validate(doc) if doc else None

    async def find_by_title(self, user_id: ObjectId, text: str, *, statuses: list[str], limit: int = 6) -> list[Task]:
        docs = await self._col.find({"user_id": user_id, "status": {"$in": statuses}, "title": contains_pattern(text)}) \
            .sort("_id", -1).limit(limit).to_list(length=limit)
        return [Task.model_validate(d) for d in docs]

    async def find_many(self, user_id: ObjectId, *, status: str | None, priority: str | None, limit: int) -> tuple[list[Task], int]:
        query: dict[str, Any] = {"user_id": user_id}
        if status:
            query["status"] = status
        if priority:
            query["priority"] = priority
        total = await self._col.count_documents(query)
        docs = await self._col.find(query).sort("due_at", 1).limit(limit).to_list(length=limit)
        return [Task.model_validate(d) for d in docs], total

    async def due_between(self, user_id: ObjectId, *, before: datetime, after: datetime | None, limit: int = 50) -> list[Task]:
        window: dict[str, Any] = {"$lt": before}
        if after:
            window["$gte"] = after
        docs = await self._col.find({"user_id": user_id, "status": "open", "due_at": window}) \
            .sort("due_at", 1).limit(limit).to_list(length=limit)
        return [Task.model_validate(d) for d in docs]

    async def update(self, user_id: ObjectId, task_id: ObjectId, changes: dict[str, Any], action: str) -> Task | None:
        now = utcnow()
        result = await self._col.update_one(
            {"_id": task_id, "user_id": user_id},
            {"$set": {**changes, "updated_at": now},
             "$push": {"history": {"at": now, "action": action, "fields": sorted(changes)}}})
        return await self.get(user_id, task_id) if result.matched_count else None

    async def delete(self, user_id: ObjectId, task_id: ObjectId) -> bool:
        return (await self._col.delete_one({"_id": task_id, "user_id": user_id})).deleted_count == 1


class ReminderRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.reminders

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> Reminder:
        now = utcnow()
        doc = {"user_id": user_id, "status": "active", "created_at": now, "updated_at": now, "last_run_at": None,
               "history": [{"at": now, "action": "created"}], **fields}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return Reminder.model_validate(doc)

    async def get(self, user_id: ObjectId, reminder_id: ObjectId) -> Reminder | None:
        doc = await self._col.find_one({"_id": reminder_id, "user_id": user_id})
        return Reminder.model_validate(doc) if doc else None

    async def find_by_message(self, user_id: ObjectId, text: str, *, statuses: list[str], limit: int = 6) -> list[Reminder]:
        docs = await self._col.find({"user_id": user_id, "status": {"$in": statuses}, "message": contains_pattern(text)}) \
            .sort("_id", -1).limit(limit).to_list(length=limit)
        return [Reminder.model_validate(d) for d in docs]

    async def find_many(self, user_id: ObjectId, *, status: str | None, limit: int) -> tuple[list[Reminder], int]:
        query: dict[str, Any] = {"user_id": user_id}
        if status:
            query["status"] = status
        total = await self._col.count_documents(query)
        docs = await self._col.find(query).sort("next_run_at", 1).limit(limit).to_list(length=limit)
        return [Reminder.model_validate(d) for d in docs], total

    async def update(self, user_id: ObjectId, reminder_id: ObjectId, changes: dict[str, Any], action: str) -> Reminder | None:
        now = utcnow()
        result = await self._col.update_one(
            {"_id": reminder_id, "user_id": user_id},
            {"$set": {**changes, "updated_at": now}, "$push": {"history": {"at": now, "action": action}}})
        return await self.get(user_id, reminder_id) if result.matched_count else None

    async def delete(self, user_id: ObjectId, reminder_id: ObjectId) -> bool:
        return (await self._col.delete_one({"_id": reminder_id, "user_id": user_id})).deleted_count == 1

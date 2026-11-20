"""Learning persistence (goals and the progress/event log). Every query includes user_id."""
from typing import Any

from bson import ObjectId

from app.core.database import Database
from app.models.learning import LearningEvent, LearningGoal
from app.services.refs import contains_pattern
from app.utils.time import utcnow


class LearningGoalRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.learning_goals

    async def create(self, user_id: ObjectId, fields: dict[str, Any]) -> LearningGoal:
        now = utcnow()
        doc = {"user_id": user_id, "status": "active", "roadmap": None, "study_plan": None, "created_at": now,
               "updated_at": now, **fields}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return LearningGoal.model_validate(doc)

    async def get(self, user_id: ObjectId, goal_id: ObjectId) -> LearningGoal | None:
        doc = await self._col.find_one({"_id": goal_id, "user_id": user_id})
        return LearningGoal.model_validate(doc) if doc else None

    async def find_by_topic(self, user_id: ObjectId, text: str, *, limit: int = 6) -> list[LearningGoal]:
        docs = await self._col.find({"user_id": user_id, "status": "active", "topic": contains_pattern(text)}) \
            .sort("_id", -1).limit(limit).to_list(length=limit)
        return [LearningGoal.model_validate(d) for d in docs]

    async def all_active(self, user_id: ObjectId, limit: int = 50) -> list[LearningGoal]:
        docs = await self._col.find({"user_id": user_id, "status": "active"}).sort("_id", -1).limit(limit).to_list(length=limit)
        return [LearningGoal.model_validate(d) for d in docs]

    async def set_fields(self, user_id: ObjectId, goal_id: ObjectId, fields: dict[str, Any]) -> LearningGoal | None:
        result = await self._col.update_one({"_id": goal_id, "user_id": user_id}, {"$set": {**fields, "updated_at": utcnow()}})
        return await self.get(user_id, goal_id) if result.matched_count else None


class LearningProgressRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.learning_progress

    async def add(self, user_id: ObjectId, goal_id: ObjectId, kind: str, origin: str, data: dict[str, Any]) -> LearningEvent:
        doc = {"user_id": user_id, "goal_id": goal_id, "kind": kind, "origin": origin, "data": data, "created_at": utcnow()}
        doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        return LearningEvent.model_validate(doc)

    async def events(self, user_id: ObjectId, goal_id: ObjectId, kind: str | None = None, limit: int = 1000) -> list[LearningEvent]:
        query: dict[str, Any] = {"user_id": user_id, "goal_id": goal_id}
        if kind:
            query["kind"] = kind
        docs = await self._col.find(query).sort("_id", 1).limit(limit).to_list(length=limit)
        return [LearningEvent.model_validate(d) for d in docs]

    async def get(self, user_id: ObjectId, event_id: ObjectId, kind: str) -> LearningEvent | None:
        doc = await self._col.find_one({"_id": event_id, "user_id": user_id, "kind": kind})
        return LearningEvent.model_validate(doc) if doc else None

    async def latest(self, user_id: ObjectId, goal_id: ObjectId, kind: str) -> LearningEvent | None:
        doc = await self._col.find({"user_id": user_id, "goal_id": goal_id, "kind": kind}).sort("_id", -1).limit(1).to_list(length=1)
        return LearningEvent.model_validate(doc[0]) if doc else None

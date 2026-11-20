"""Execution persistence. Every query is scoped by user_id; state changes are compare-and-set on the status."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.execution import ExecutionRecord, StepRecord
from app.schemas.execution import ExecutionPlan, ExecutionState, can_transition
from app.utils.time import utcnow


class ExecutionRepository:
    def __init__(self, db: Database) -> None:
        self._plans = db.execution_plans
        self._col = db.executions

    async def create(self, *, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId, intent: str,
                     plan: ExecutionPlan | None, plan_hash: str | None, state: ExecutionState,
                     error: dict[str, Any] | None = None) -> tuple[ExecutionRecord, bool]:
        """Create the execution for a user message, or return the existing one (`created=False`)."""
        existing = await self.get_by_message(user_id, user_message_id)
        if existing:
            return existing, False
        now = utcnow()
        try:
            plan_id = None
            if plan is not None:
                plan_id = (await self._plans.insert_one({
                    "user_id": user_id, "conversation_id": conversation_id, "user_message_id": user_message_id,
                    "plan": plan.model_dump(mode="json"), "plan_hash": plan_hash, "created_at": now})).inserted_id
            steps = {s.step_id: StepRecord(step_id=s.step_id, agent=s.agent.value, action=s.action, tool_name=s.tool_name,
                                           description=s.description).model_dump(mode="json")
                     for s in (plan.steps if plan else [])}
            doc: dict[str, Any] = {
                "user_id": user_id, "conversation_id": conversation_id, "user_message_id": user_message_id,
                "plan_id": plan_id, "intent": intent, "status": state.value,
                "plan": plan.model_dump(mode="json") if plan else None, "plan_hash": plan_hash,
                "requires_confirmation": bool(plan and plan.requires_confirmation),
                "step_order": [s.step_id for s in (plan.steps if plan else [])], "steps": steps,
                "result": None, "error": error, "created_at": now, "updated_at": now, "started_at": None,
                "completed_at": now if state is ExecutionState.FAILED else None}
            doc["_id"] = (await self._col.insert_one(doc)).inserted_id
        except DuplicateKeyError:  # lost a race with a concurrent identical request
            existing = await self.get_by_message(user_id, user_message_id)
            if existing:
                return existing, False
            raise
        return ExecutionRecord.model_validate(doc), True

    async def get(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord | None:
        doc = await self._col.find_one({"_id": execution_id, "user_id": user_id})
        return ExecutionRecord.model_validate(doc) if doc else None

    async def get_by_message(self, user_id: ObjectId, user_message_id: ObjectId) -> ExecutionRecord | None:
        doc = await self._col.find_one({"user_id": user_id, "user_message_id": user_message_id})
        return ExecutionRecord.model_validate(doc) if doc else None

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int, conversation_id: ObjectId | None = None,
                        state: ExecutionState | None = None) -> tuple[list[ExecutionRecord], int]:
        query: dict[str, Any] = {"user_id": user_id}
        if conversation_id:
            query["conversation_id"] = conversation_id
        if state:
            query["status"] = state.value
        total = await self._col.count_documents(query)
        docs = await self._col.find(query).sort("_id", -1).skip((page - 1) * page_size).limit(page_size) \
            .to_list(length=page_size)
        return [ExecutionRecord.model_validate(d) for d in docs], total

    async def transition(self, user_id: ObjectId, execution_id: ObjectId, from_states: list[ExecutionState],
                         to_state: ExecutionState, extra: dict[str, Any] | None = None) -> bool:
        """Atomic status change. Returns False if the execution is not in one of `from_states` (someone else won)."""
        for source in from_states:
            if not can_transition(source, to_state):
                raise ValueError(f"illegal execution transition {source} -> {to_state}")
        result = await self._col.update_one(
            {"_id": execution_id, "user_id": user_id, "status": {"$in": [s.value for s in from_states]}},
            {"$set": {**(extra or {}), "status": to_state.value, "updated_at": utcnow()}})
        return result.matched_count == 1

    async def update_step(self, user_id: ObjectId, execution_id: ObjectId, step_id: str, fields: dict[str, Any],
                          *, only_in: list[ExecutionState]) -> bool:
        update = {f"steps.{step_id}.{k}": v for k, v in fields.items()}
        update["updated_at"] = utcnow()
        result = await self._col.update_one(
            {"_id": execution_id, "user_id": user_id, "status": {"$in": [s.value for s in only_in]}}, {"$set": update})
        return result.matched_count == 1

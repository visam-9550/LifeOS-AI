"""Module 2 workflow nodes. Single responsibility each; they call services only (no repositories, no queries) and
return partial state updates. Expected execution errors become a persisted FAILED execution plus a clear reply."""
from typing import Any

from bson import ObjectId
from langgraph.config import get_stream_writer

from app.core.errors import ExecutionError, UnsupportedActionError
from app.graphs.state import AssistantState
from app.services.execution_service import ExecutionService
from app.services.follow_ups import from_execution
from app.services.planning_service import PlanningService


class ExecutionNodes:
    def __init__(self, *, planning: PlanningService, executions: ExecutionService) -> None:
        self._planning = planning
        self._executions = executions

    @staticmethod
    def _ids(state: AssistantState) -> tuple[ObjectId, ObjectId, ObjectId]:
        return ObjectId(state["user_id"]), ObjectId(state["conversation_id"]), ObjectId(state["user_message_id"])

    async def _planning_failed(self, state: AssistantState, exc: ExecutionError) -> dict[str, Any]:
        user_id, conversation_id, message_id = self._ids(state)
        record = await self._executions.record_planning_failure(
            user_id=user_id, conversation_id=conversation_id, user_message_id=message_id,
            intent=state["intent"].primary_intent, error=exc)
        return {"execution_id": str(record.id), "execution_state": record.status}

    async def build_plan(self, state: AssistantState) -> dict[str, Any]:
        try:
            plan = await self._planning.build_plan(
                intent=state["intent"], message=state["user_message"], history=state["history"],
                summary=state.get("summary"), user_context=state["user_context"], request_id=state["user_message_id"])
        except UnsupportedActionError as exc:
            # No approved action fits a QUESTION ("I spend too much on food, how can I save?"): answer it in conversation instead of
            # replying "I can't do that". A request to DO something that no action covers is still reported honestly.
            if not state["intent"].requires_action:
                return {"answer_directly": True}
            return await self._planning_failed(state, exc)
        except ExecutionError as exc:
            return await self._planning_failed(state, exc)
        return {"plan": plan}

    async def validate_plan(self, state: AssistantState) -> dict[str, Any]:
        """Re-check the plan against the action/tool registries, then persist it. Resumes an existing execution on retry."""
        user_id, conversation_id, message_id = self._ids(state)
        try:
            self._planning.revalidate(state["plan"])
        except ExecutionError as exc:
            return await self._planning_failed(state, exc)
        try:
            record = await self._executions.register(user_id=user_id, conversation_id=conversation_id,
                                                     user_message_id=message_id, plan=state["plan"])
        except ExecutionError as exc:  # e.g. a tool's bind hook refused the plan
            return await self._planning_failed(state, exc)
        return {"execution_id": str(record.id), "execution_state": record.status}

    async def authorize_plan(self, state: AssistantState) -> dict[str, Any]:
        record = await self._executions.authorize(ObjectId(state["user_id"]), ObjectId(state["execution_id"]))
        return {"execution_state": record.status}

    async def request_confirmation(self, state: AssistantState) -> dict[str, Any]:
        record = await self._executions.refresh_confirmation(ObjectId(state["user_id"]), ObjectId(state["execution_id"]))
        return {"execution_state": record.status}

    async def execute_plan(self, state: AssistantState) -> dict[str, Any]:
        record = await self._executions.execute(ObjectId(state["user_id"]), ObjectId(state["execution_id"]))
        return {"execution_state": record.status}

    async def verify_results(self, state: AssistantState) -> dict[str, Any]:
        verdict = await self._executions.verify(ObjectId(state["user_id"]), ObjectId(state["execution_id"]))
        return {"verdict": verdict.__dict__}

    async def persist_execution(self, state: AssistantState) -> dict[str, Any]:
        record = await self._executions.finalize(ObjectId(state["user_id"]), ObjectId(state["execution_id"]),
                                                 state["verdict"])
        return {"execution_state": record.status}

    async def compose_execution_response(self, state: AssistantState) -> dict[str, Any]:
        """Reply text is rendered from verified, persisted facts only: it can never claim an unconfirmed success."""
        user_id = ObjectId(state["user_id"])
        record = await self._executions.get(user_id, ObjectId(state["execution_id"]))
        view = await self._executions.view(record)
        text = self._executions.render_message(record, view.confirmation_expires_at)
        follow, asking = from_execution(record)
        if asking:  # waiting for details: the reply asks clear numbered questions instead of naming raw fields
            text = asking
        summary = view.model_dump(mode="json")
        writer = get_stream_writer()
        writer({"type": "execution", "data": summary})
        writer({"type": "token", "text": text})
        return {"response": text, "execution_status": self._executions.chat_status(record), "handoff": [],
                "execution_summary": summary, "execution_state": record.status, "follow_up": follow.model_dump(mode="json") if follow else None}

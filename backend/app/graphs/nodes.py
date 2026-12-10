"""Workflow nodes. Each node does one job and returns a partial state update.

Nodes emit UI events through LangGraph's custom stream writer ("intent" and "token" events);
when the graph is run with `ainvoke` the writer is a no-op, so one code path serves both the
normal and the streaming endpoint.
"""
import time
from collections.abc import Callable
from typing import Any

from bson import ObjectId
from langgraph.config import get_stream_writer

from app.utils.when import local_now_text

from app.agents.supervisor.intent_classifier import IntentClassifier, validate_intent_result
from app.agents.supervisor.intent_router import build_handoffs, decide_route
from app.agents.supervisor.response_generator import ResponseGenerator
from app.core.errors import AuthenticationError
from app.graphs.state import AssistantState
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.user_repository import UserRepository
from app.schemas.intent import Intent
from app.services.context_service import ContextService
from app.utils.time import utcnow


class AssistantNodes:
    def __init__(self, *, users: UserRepository, context: ContextService, classifier: IntentClassifier,
                 responder: ResponseGenerator, messages: MessageRepository,
                 conversations: ConversationRepository,
                 is_executable: Callable[[Intent], bool] | None = None) -> None:
        self._is_executable = is_executable
        self._users = users
        self._context = context
        self._classifier = classifier
        self._responder = responder
        self._messages = messages
        self._conversations = conversations

    async def load_user_context(self, state: AssistantState) -> dict[str, Any]:
        user = await self._users.get_by_id(ObjectId(state["user_id"]))
        if not user or not user.is_active:
            raise AuthenticationError()
        # Only non-sensitive fields reach prompts (no email, no hash).
        return {"user_context": {"first_name": user.full_name.split()[0],
                                 "now_utc": utcnow().strftime("%Y-%m-%d %H:%M UTC"),
                                 "timezone": user.preferences.timezone,
                                 "local_now": local_now_text(user.preferences.timezone)}}

    async def load_history(self, state: AssistantState) -> dict[str, Any]:
        ctx = await self._context.load(ObjectId(state["user_id"]), ObjectId(state["conversation_id"]),
                                       ObjectId(state["user_message_id"]))
        return {"history": ctx.history, "summary": ctx.summary}

    async def classify_intent(self, state: AssistantState) -> dict[str, Any]:
        intent = await self._classifier.classify(state["user_message"], state["history"], state.get("summary"),
                                                 state["user_context"])
        return {"intent": intent}

    async def validate_intent(self, state: AssistantState) -> dict[str, Any]:
        intent = validate_intent_result(state["intent"])
        get_stream_writer()({"type": "intent", "data": {
            **intent.model_dump(mode="json", exclude={"execution_summary"})}})
        return {"intent": intent}

    async def generate_clarification(self, state: AssistantState) -> dict[str, Any]:
        question = await self._responder.clarification_question(state["intent"])
        get_stream_writer()({"type": "token", "text": question})
        follow = await self._responder.follow_ups(user_message=state["user_message"], reply=question, clarification=True)
        if follow is not None and follow.questions:
            follow = follow.model_copy(update={"lead": question[:300]})
        return {"response": question, "execution_status": "clarification_needed", "handoff": [],
                "follow_up": follow.model_dump(mode="json") if follow else None}

    async def route_request(self, state: AssistantState) -> dict[str, Any]:
        decision = decide_route(state["intent"])
        return {"route": decision.route, "execution_status": decision.execution_status}

    async def general_path(self, state: AssistantState) -> dict[str, Any]:
        return {"handoff": []}

    async def agent_handoff(self, state: AssistantState) -> dict[str, Any]:
        # Module 1: metadata only. Specialist executors plug in here via the agent registry.
        return {"handoff": build_handoffs(state["intent"], self._is_executable)}

    def _connected(self, intent) -> dict[str, bool] | None:
        if self._is_executable is None:
            return None
        return {i.value: bool(self._is_executable(i)) for i in intent.intents if i is not Intent.GENERAL}

    async def generate_response(self, state: AssistantState) -> dict[str, Any]:
        writer = get_stream_writer()
        messages = self._responder.build_messages(
            message=state["user_message"], history=state["history"], summary=state.get("summary"),
            user_context=state["user_context"], intent=state["intent"], handoff=state["route"] == "handoff",
            connected=self._connected(state["intent"]))
        chunks: list[str] = []
        async for text in self._responder.stream_response(messages):
            chunks.append(text)
            writer({"type": "token", "text": text})
        response = "".join(chunks).strip()
        follow = await self._responder.follow_ups(user_message=state["user_message"], reply=response, clarification=False)
        return {"response": response, "follow_up": follow.model_dump(mode="json") if follow else None}

    async def save_response(self, state: AssistantState) -> dict[str, Any]:
        """Persist the assistant reply. Runs only after successful generation."""
        intent = state["intent"]
        user_id, conversation_id = ObjectId(state["user_id"]), ObjectId(state["conversation_id"])
        user_message_id = ObjectId(state["user_message_id"])
        metadata = {**intent.model_dump(mode="json", exclude={"primary_intent", "intent_reason", "target_agents"}),
                    "execution_status": state["execution_status"], "handoff": state.get("handoff", []),
                    "latency_ms": int((time.monotonic() - state["started_at"]) * 1000)}
        if state.get("execution_summary"):  # Module 2: lets history and idempotent replays show the execution
            metadata["execution"] = state["execution_summary"]
        if state.get("follow_up"):
            metadata["follow_up"] = state["follow_up"]
        saved = await self._messages.create_assistant_message(
            user_id, conversation_id, user_message_id, state["response"], intent.primary_intent.value,
            intent.intent_reason, [a.value for a in intent.target_agents], metadata)
        await self._messages.set_status(user_id, user_message_id, "completed")
        await self._conversations.touch_after_message(user_id, conversation_id, state["response"])
        return {"assistant_message_id": str(saved.id), "assistant_created_at": saved.created_at}

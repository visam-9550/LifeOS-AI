"""Assistant orchestration: ownership, persistence ordering, idempotency, workflow execution.

Persistence order (brief §7.1): verify ownership -> create conversation if needed -> save the user
message -> run the LangGraph workflow (which saves the assistant reply only after successful
generation) -> on failure keep the user message and record the failure separately.
"""
import logging
import pprint
import time
from collections.abc import AsyncIterator
from typing import Any

from bson import ObjectId

from app.agents.supervisor.intent_classifier import IntentClassifier
from app.core.config import Settings
from app.core.errors import AppError, ConversationNotFoundError, RequestInProgressError, WorkflowError
from app.core.logging import audit
from app.graphs.state import AssistantState
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.schemas.assistant import ChatRequest, ChatResponse
from app.schemas.intent import IntentResult
from app.services.context_service import ContextService
from app.services.title_service import TitleService
from app.utils.ids import parse_object_id
from app.utils.redact import redact

PLACEHOLDER_TITLE_CHARS = 60
Event = dict[str, Any]


def placeholder_title(content: str) -> str:
    text = " ".join(content.split())
    return text if len(text) <= PLACEHOLDER_TITLE_CHARS else text[:PLACEHOLDER_TITLE_CHARS - 1].rstrip() + "…"


class AssistantService:
    def __init__(self, *, settings: Settings, conversations: ConversationRepository, messages: MessageRepository,
                 context: ContextService, classifier: IntentClassifier, graph: Any, titles: TitleService) -> None:
        self._settings = settings
        self._conversations = conversations
        self._messages = messages
        self._context = context
        self._classifier = classifier
        self._graph = graph
        self._titles = titles
        self._inflight: set[str] = set()  # conversation ids currently being processed (per process)

    # ---------------------------------------------------------------- public API
    async def classify_only(self, user: User, content: str, conversation_id: str | None) -> IntentResult:
        """Classification without persistence or response generation."""
        history, summary = [], None
        if conversation_id:
            conv = await self._get_owned(user.id, conversation_id)
            ctx = await self._context.load(user.id, conv.id, None)
            history, summary = ctx.history, ctx.summary
        return await self._classifier.classify(content, history, summary, {"first_name": user.full_name.split()[0]})

    async def resolve_conversation(self, user: User, request: ChatRequest) -> Conversation:
        """Ownership check for an existing conversation, or creation of a new one."""
        if request.conversation_id:
            return await self._get_owned(user.id, request.conversation_id)
        return await self._conversations.create(user.id, placeholder_title(request.content), "placeholder")

    async def chat(self, user: User, request: ChatRequest) -> ChatResponse:
        conversation = await self.resolve_conversation(user, request)
        done: ChatResponse | None = None
        async for event in self.run(user, request, conversation):
            if event["type"] == "done":
                done = event["data"]
        if done is None:  # defensive: workflow ended without a final answer
            raise WorkflowError()
        return done

    async def stream_events(self, user: User, request: ChatRequest, conversation: Conversation) -> AsyncIterator[Event]:
        """Same pipeline as `chat`, but failures become a terminal `error` event (headers already sent)."""
        try:
            async for event in self.run(user, request, conversation):
                yield event
        except AppError as exc:
            yield {"type": "error", "data": {"code": exc.code, "message": exc.message}}
        except Exception:  # headers are already sent; surface a generic terminal event instead of a broken stream
            logging.getLogger("lifeos.assistant").exception("stream failed")
            yield {"type": "error", "data": {"code": "internal_error", "message": AppError.message}}

    # ---------------------------------------------------------------- pipeline
    async def run(self, user: User, request: ChatRequest, conversation: Conversation) -> AsyncIterator[Event]:
        key = str(conversation.id)
        if key in self._inflight:
            raise RequestInProgressError()
        self._inflight.add(key)
        try:
            user_message, cached = await self._persist_user_message(user.id, conversation.id, request)
            yield {"type": "conversation", "data": {"conversation_id": key, "user_message_id": str(user_message.id)}}
            if cached is not None:  # idempotent replay of an already-answered request
                yield {"type": "done", "data": cached}
                return

            state: AssistantState = {"user_id": str(user.id), "conversation_id": key, "user_message_id": str(user_message.id),
                                     "user_message": request.content, "started_at": time.monotonic()}
            final: dict[str, Any] = {}
            try:
                async for mode, chunk in self._graph.astream(state, stream_mode=["custom", "values"]):
                    pprint(f"assistant_service.run: mode={mode} chunk={chunk}")
                    if mode == "custom":
                        yield chunk  # {"type": "intent" | "token", ...}
                    else:
                        final = chunk
                if "assistant_message_id" not in final:
                    raise WorkflowError()
            except Exception as exc:
                await self._record_failure(user.id, conversation.id, user_message.id, exc)
                if isinstance(exc, AppError):
                    raise
                raise WorkflowError() from exc

            # First exchange of a conversation that still has its placeholder title: title it asynchronously.
            if conversation.title_source == "placeholder" and await self._messages.count(user.id, conversation.id) <= 2:
                self._titles.schedule(user.id, conversation.id, request.content)  # never delays the reply
            yield {"type": "done", "data": self._response_from_state(final, key, str(user_message.id))}
        finally:
            self._inflight.discard(key)

    # ---------------------------------------------------------------- helpers
    async def _get_owned(self, user_id: ObjectId, conversation_id: str) -> Conversation:
        conversation = await self._conversations.get(user_id, parse_object_id(conversation_id))
        if not conversation:
            raise ConversationNotFoundError()
        return conversation

    async def _persist_user_message(self, user_id: ObjectId, conversation_id: ObjectId,
                                    request: ChatRequest) -> tuple[Message, ChatResponse | None]:
        if request.client_request_id:
            existing = await self._messages.get_by_client_request_id(user_id, conversation_id, request.client_request_id)
            if existing:
                reply = await self._messages.get_reply(user_id, conversation_id, existing.id)
                if reply:
                    return existing, self._response_from_message(reply, existing.id)
                await self._messages.set_status(user_id, existing.id, "pending")  # retry of a failed send
                return existing, None
        message = await self._messages.create_user_message(user_id, conversation_id, request.content,
                                                           request.client_request_id)
        return message, None

    async def _record_failure(self, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId,
                              exc: Exception) -> None:
        """Preserve the user message, mark it failed and store debugging info separately.
        Must never raise (e.g. when MongoDB itself is the thing that failed)."""
        try:
            await self._messages.set_status(user_id, user_message_id, "failed")
            await self._messages.record_failure(
                user_id=user_id, conversation_id=conversation_id, user_message_id=user_message_id,
                error_code=exc.code if isinstance(exc, AppError) else "unexpected_error",
                error_type=type(exc).__name__, detail=redact(str(exc)), node=getattr(exc, "failed_node", None))
        except Exception:
            logging.getLogger("lifeos.assistant").exception("could not record execution failure")
        audit("assistant_failed", user_id=str(user_id), conversation_id=str(conversation_id),
              error_type=type(exc).__name__, node=getattr(exc, "failed_node", None))

    @staticmethod
    def _response_from_state(state: dict[str, Any], conversation_id: str, user_message_id: str) -> ChatResponse:
        intent: IntentResult = state["intent"]
        return ChatResponse(
            conversation_id=conversation_id, message_id=state["assistant_message_id"], user_message_id=user_message_id,
            response=state["response"], primary_intent=intent.primary_intent, intents=intent.intents,
            target_agents=intent.target_agents, intent_reason=intent.intent_reason, confidence=intent.confidence,
            requires_action=intent.requires_action, requires_clarification=intent.requires_clarification,
            clarification_question=intent.clarification_question, extracted_entities=intent.extracted_entities,
            execution_status=state["execution_status"], execution=state.get("execution_summary"),
            created_at=state["assistant_created_at"])

    @staticmethod
    def _response_from_message(reply: Message, user_message_id: ObjectId) -> ChatResponse:
        meta = reply.metadata
        return ChatResponse(
            conversation_id=str(reply.conversation_id), message_id=str(reply.id), user_message_id=str(user_message_id),
            response=reply.content, primary_intent=reply.intent, intents=meta.get("intents", [reply.intent]),
            target_agents=reply.target_agents, intent_reason=reply.intent_reason or "",
            confidence=meta.get("confidence", 0.0), requires_action=meta.get("requires_action", False),
            requires_clarification=meta.get("requires_clarification", False),
            clarification_question=meta.get("clarification_question"),
            extracted_entities=meta.get("extracted_entities", []),
            execution_status=meta.get("execution_status", "completed"), execution=meta.get("execution"),
            created_at=reply.created_at)

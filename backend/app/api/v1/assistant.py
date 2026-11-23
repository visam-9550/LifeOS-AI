import json
from collections.abc import AsyncIterator
from pprint import pprint

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.assistant import ChatRequest, ChatResponse, ClassifyRequest, HealthResponse
from app.schemas.intent import IntentResult

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/health", response_model=HealthResponse)
async def health(container: Container = Depends(get_container)) -> HealthResponse:
    """Public and intentionally minimal: reports configuration state, never secrets."""
    configured = container.settings.llm_configured
    return HealthResponse(status="ok" if configured else "degraded", llm_configured=configured,
                          llm_provider=container.settings.llm_provider)


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(rate_limit_by_user("chat"))])
async def chat(payload: ChatRequest, user: User = Depends(current_user),
               container: Container = Depends(get_container)) -> ChatResponse:
    return await container.assistant_service.chat(user, payload)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("/chat/stream", dependencies=[Depends(rate_limit_by_user("chat"))])
async def chat_stream(payload: ChatRequest, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> StreamingResponse:
    """Server-sent events: conversation -> intent -> token* -> done (or error)."""
    service = container.assistant_service
    # Ownership/validation errors happen here, before the stream starts, so they return proper HTTP statuses.
    conversation = await service.resolve_conversation(user, payload)
    pprint(f"chat_stream: user={user.id} conversation={conversation.id} payload={payload}")
    async def events() -> AsyncIterator[str]:
        async for event in service.stream_events(user, payload, conversation):
            kind = event["type"]
            if kind == "token":
                yield _sse("token", {"text": event["text"]})
            elif kind == "done":
                yield _sse("done", event["data"].model_dump(mode="json"))
            else:
                yield _sse(kind, event["data"])

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.post("/classify-intent", response_model=IntentResult, dependencies=[Depends(rate_limit_by_user("classify"))])
async def classify_intent(payload: ClassifyRequest, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> IntentResult:
    return await container.assistant_service.classify_only(user, payload.content, payload.conversation_id)

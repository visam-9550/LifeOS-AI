from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import current_user, repository
from app.repositories import Repository
from app.schemas.assistant import AssistantResponse, ChatRequest
from app.services.assistant_service import AssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.post("/chat", response_model=AssistantResponse)
async def chat(payload: ChatRequest, user=Depends(current_user), repo: Repository = Depends(repository)):
    user_id = str(user["_id"])
    conversation = await repo.get_conversation(payload.conversation_id, user_id) if payload.conversation_id else None
    if payload.conversation_id and not conversation:
        raise HTTPException(404, detail={"code": "conversation_not_found", "message": "Conversation not found."})
    if not conversation:
        conversation = await repo.create_conversation(user_id, payload.content[:60].strip() or "New conversation")
    conversation_id = str(conversation["_id"])
    history = await repo.recent_messages(conversation_id, user_id)
    now = datetime.now(timezone.utc)
    user_message_id = await repo.add_message({"conversation_id": conversation_id, "user_id": user_id, "role": "user",
                                               "content": payload.content, "created_at": now})
    del user_message_id
    try:
        intent, response_text = await AssistantService().run(payload.content, history)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, detail={"code": "assistant_failed", "message": "The assistant provider failed. Try again."}) from exc
    assistant_id = await repo.add_message({"conversation_id": conversation_id, "user_id": user_id, "role": "assistant",
                                           "content": response_text, "intent": intent.primary_intent.value,
                                           "intent_reason": intent.intent_reason,
                                           "target_agents": [agent.value for agent in intent.target_agents],
                                           "metadata": intent.model_dump(mode="json"), "created_at": datetime.now(timezone.utc)})
    return {"conversation_id": conversation_id, "message_id": assistant_id, "response": response_text,
            **intent.model_dump(), "execution_status": "handoff_prepared" if intent.target_agents else "completed",
            "created_at": datetime.now(timezone.utc)}


@router.post("/classify-intent")
async def classify(payload: ChatRequest, user=Depends(current_user), repo: Repository = Depends(repository)):
    history = await repo.recent_messages(payload.conversation_id, str(user["_id"])) if payload.conversation_id else []
    return await AssistantService().classify(payload.content, history)


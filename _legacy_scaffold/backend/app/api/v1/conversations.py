from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import current_user, repository
from app.repositories import Repository
from app.schemas.conversation import ConversationCreate, ConversationResponse, ConversationUpdate, MessageResponse

router = APIRouter(prefix="/conversations", tags=["conversations"])


def conversation_response(item: dict) -> dict:
    return {"id": str(item["_id"]), "title": item["title"], "status": item["status"], "created_at": item["created_at"],
            "updated_at": item["updated_at"], "last_message_at": item.get("last_message_at")}


@router.post("", response_model=ConversationResponse, status_code=201)
async def create(payload: ConversationCreate, user=Depends(current_user), repo: Repository = Depends(repository)):
    return conversation_response(await repo.create_conversation(str(user["_id"]), payload.title))


@router.get("", response_model=list[ConversationResponse])
async def list_all(user=Depends(current_user), repo: Repository = Depends(repository)):
    return [conversation_response(item) for item in await repo.list_conversations(str(user["_id"]))]


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_one(conversation_id: str, user=Depends(current_user), repo: Repository = Depends(repository)):
    item = await repo.get_conversation(conversation_id, str(user["_id"]))
    if not item:
        raise HTTPException(404, detail={"code": "conversation_not_found", "message": "Conversation not found."})
    return conversation_response(item)


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update(conversation_id: str, payload: ConversationUpdate, user=Depends(current_user), repo: Repository = Depends(repository)):
    item = await repo.get_conversation(conversation_id, str(user["_id"]))
    if not item:
        raise HTTPException(404, detail={"code": "conversation_not_found", "message": "Conversation not found."})
    changes = payload.model_dump(exclude_none=True)
    if changes:
        await repo.db.conversations.update_one({"_id": item["_id"], "user_id": str(user["_id"])}, {"$set": changes})
        item.update(changes)
    return conversation_response(item)


@router.delete("/{conversation_id}", status_code=204)
async def delete(conversation_id: str, user=Depends(current_user), repo: Repository = Depends(repository)):
    item = await repo.get_conversation(conversation_id, str(user["_id"]))
    if not item:
        raise HTTPException(404, detail={"code": "conversation_not_found", "message": "Conversation not found."})
    await repo.db.conversations.delete_one({"_id": item["_id"], "user_id": str(user["_id"])})
    await repo.db.messages.delete_many({"conversation_id": conversation_id, "user_id": str(user["_id"])})


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
async def messages(conversation_id: str, user=Depends(current_user), repo: Repository = Depends(repository)):
    if not await repo.get_conversation(conversation_id, str(user["_id"])):
        raise HTTPException(404, detail={"code": "conversation_not_found", "message": "Conversation not found."})
    return [{"id": str(item["_id"]), "role": item["role"], "content": item["content"], "intent": item.get("intent"),
             "intent_reason": item.get("intent_reason"), "target_agents": item.get("target_agents", []),
             "metadata": item.get("metadata", {}), "created_at": item["created_at"]}
            for item in await repo.messages(conversation_id, str(user["_id"]))]


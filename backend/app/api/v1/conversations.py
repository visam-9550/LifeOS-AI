from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.conversation import (ConversationCreate, ConversationPage, ConversationResponse, ConversationUpdate)
from app.schemas.message import MessagePage, MessageResponse
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationResponse, status_code=201)
async def create_conversation(payload: ConversationCreate, user: User = Depends(current_user),
                              container: Container = Depends(get_container)) -> ConversationResponse:
    return ConversationResponse.from_model(await container.conversation_service.create(user.id, payload.title))


@router.get("", response_model=ConversationPage)
async def list_conversations(
    page: int = Query(1, ge=1, le=10_000), page_size: int = Query(30, ge=1, le=100),
    status: Literal["active", "archived"] | None = None, q: str | None = Query(None, max_length=100),
    user: User = Depends(current_user), container: Container = Depends(get_container),
) -> ConversationPage:
    items, total = await container.conversation_service.list_page(user.id, page=page, page_size=page_size, status=status,
                                                             search=q)
    return ConversationPage(items=[ConversationResponse.from_model(c) for c in items], total=total, page=page,
                            page_size=page_size, has_more=page * page_size < total)


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(conversation_id: str, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> ConversationResponse:
    return ConversationResponse.from_model(
        await container.conversation_service.get(user.id, parse_object_id(conversation_id)))


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(conversation_id: str, payload: ConversationUpdate, user: User = Depends(current_user),
                              container: Container = Depends(get_container)) -> ConversationResponse:
    return ConversationResponse.from_model(
        await container.conversation_service.update(user.id, parse_object_id(conversation_id), payload))


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, user: User = Depends(current_user),
                              container: Container = Depends(get_container)) -> Response:
    await container.conversation_service.delete(user.id, parse_object_id(conversation_id))
    return Response(status_code=204)


@router.get("/{conversation_id}/messages", response_model=MessagePage)
async def list_messages(conversation_id: str, limit: int = Query(50, ge=1, le=100), before: str | None = None,
                        user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> MessagePage:
    messages, has_more = await container.conversation_service.messages_page(
        user.id, parse_object_id(conversation_id), limit=limit, before=parse_object_id(before) if before else None)
    return MessagePage(items=[MessageResponse.from_model(m) for m in messages], has_more=has_more,
                       next_cursor=str(messages[0].id) if has_more and messages else None)

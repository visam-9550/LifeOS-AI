"""Conversation CRUD with ownership enforcement. Callers pass the authenticated user's id only."""
from bson import ObjectId

from app.core.errors import ConversationNotFoundError
from app.core.logging import audit
from app.models.conversation import Conversation
from app.models.message import Message
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.schemas.conversation import ConversationUpdate


class ConversationService:
    def __init__(self, conversations: ConversationRepository, messages: MessageRepository) -> None:
        self._conversations = conversations
        self._messages = messages

    async def create(self, user_id: ObjectId, title: str, title_source: str = "user") -> Conversation:
        # An explicitly requested title counts as user-provided; the async generator leaves it alone.
        source = "placeholder" if title == "New conversation" else title_source
        return await self._conversations.create(user_id, title, source)

    async def get(self, user_id: ObjectId, conversation_id: ObjectId) -> Conversation:
        conversation = await self._conversations.get(user_id, conversation_id)
        if not conversation:  # same error for "missing" and "someone else's": no existence leak
            raise ConversationNotFoundError()
        return conversation

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int, status: str | None, search: str | None):
        return await self._conversations.list_page(user_id, page=page, page_size=page_size, status=status, search=search)

    async def update(self, user_id: ObjectId, conversation_id: ObjectId, payload: ConversationUpdate) -> Conversation:
        changes: dict = {}
        if payload.title is not None:
            changes.update(title=payload.title, title_source="user")
        if payload.status is not None:
            changes["status"] = payload.status
        updated = await self._conversations.update(user_id, conversation_id, changes)
        if not updated:
            raise ConversationNotFoundError()
        return updated

    async def delete(self, user_id: ObjectId, conversation_id: ObjectId) -> None:
        if not await self._conversations.delete(user_id, conversation_id):
            raise ConversationNotFoundError()
        audit("conversation_deleted", user_id=str(user_id), conversation_id=str(conversation_id))

    async def messages_page(self, user_id: ObjectId, conversation_id: ObjectId, *, limit: int,
                            before: ObjectId | None) -> tuple[list[Message], bool]:
        await self.get(user_id, conversation_id)  # ownership check
        return await self._messages.list_page(user_id, conversation_id, limit=limit, before=before)

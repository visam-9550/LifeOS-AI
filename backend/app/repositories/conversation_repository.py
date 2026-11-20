"""Conversation persistence. EVERY query is scoped by user_id (ownership enforced at the data layer)."""
import re

from bson import ObjectId

from app.core.database import Database
from app.models.conversation import Conversation
from app.utils.time import utcnow

PREVIEW_LENGTH = 140


class ConversationRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.conversations
        self._messages = db.messages

    async def create(self, user_id: ObjectId, title: str, title_source: str = "placeholder") -> Conversation:
        now = utcnow()
        doc = {"user_id": user_id, "title": title, "title_source": title_source, "status": "active",
               "created_at": now, "updated_at": now, "last_message_at": None, "last_message_preview": None,
               "summary": None, "summary_up_to": None}
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        return Conversation.model_validate(doc)

    async def get(self, user_id: ObjectId, conversation_id: ObjectId) -> Conversation | None:
        doc = await self._col.find_one({"_id": conversation_id, "user_id": user_id})
        return Conversation.model_validate(doc) if doc else None

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int, status: str | None,
                        search: str | None) -> tuple[list[Conversation], int]:
        query: dict = {"user_id": user_id}
        if status:
            query["status"] = status
        if search:
            # Escaped so user input can never act as a regex (also avoids ReDoS).
            query["title"] = {"$regex": re.escape(search.strip()), "$options": "i"}
        total = await self._col.count_documents(query)
        cursor = self._col.find(query).sort("updated_at", -1).skip((page - 1) * page_size).limit(page_size)
        return [Conversation.model_validate(d) for d in await cursor.to_list(length=page_size)], total

    async def update(self, user_id: ObjectId, conversation_id: ObjectId, changes: dict) -> Conversation | None:
        changes = {**changes, "updated_at": utcnow()}
        result = await self._col.update_one({"_id": conversation_id, "user_id": user_id}, {"$set": changes})
        return await self.get(user_id, conversation_id) if result.matched_count else None

    async def delete(self, user_id: ObjectId, conversation_id: ObjectId) -> bool:
        result = await self._col.delete_one({"_id": conversation_id, "user_id": user_id})
        if result.deleted_count:
            await self._messages.delete_many({"conversation_id": conversation_id, "user_id": user_id})
        return bool(result.deleted_count)

    async def touch_after_message(self, user_id: ObjectId, conversation_id: ObjectId, preview: str) -> None:
        now = utcnow()
        await self._col.update_one({"_id": conversation_id, "user_id": user_id},
                                   {"$set": {"updated_at": now, "last_message_at": now,
                                             "last_message_preview": " ".join(preview.split())[:PREVIEW_LENGTH]}})

    async def set_generated_title(self, user_id: ObjectId, conversation_id: ObjectId, title: str) -> None:
        """Only replaces placeholder titles, so a manual rename is never overwritten by the async title task."""
        await self._col.update_one({"_id": conversation_id, "user_id": user_id, "title_source": "placeholder"},
                                   {"$set": {"title": title, "title_source": "generated"}})

    async def set_summary(self, user_id: ObjectId, conversation_id: ObjectId, summary: str, up_to: ObjectId) -> None:
        await self._col.update_one({"_id": conversation_id, "user_id": user_id},
                                   {"$set": {"summary": summary, "summary_up_to": up_to}})

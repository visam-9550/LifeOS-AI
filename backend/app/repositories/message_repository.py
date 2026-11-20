"""Message persistence. Messages are ordered by _id (monotonic ObjectId), queries are user-scoped."""
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.models.message import ExecutionFailure, Message
from app.utils.time import utcnow


class MessageRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.messages
        self._failures = db.execution_failures

    async def create_user_message(self, user_id: ObjectId, conversation_id: ObjectId, content: str,
                                  client_request_id: str | None) -> Message:
        doc: dict[str, Any] = {"conversation_id": conversation_id, "user_id": user_id, "role": "user", "content": content,
                               "intent": None, "intent_reason": None, "target_agents": [], "metadata": {},
                               "created_at": utcnow(), "status": "pending"}
        if client_request_id:
            doc["client_request_id"] = client_request_id
        try:
            result = await self._col.insert_one(doc)
        except DuplicateKeyError:
            existing = await self.get_by_client_request_id(user_id, conversation_id, client_request_id or "")
            if existing:
                return existing
            raise
        doc["_id"] = result.inserted_id
        return Message.model_validate(doc)

    async def create_assistant_message(self, user_id: ObjectId, conversation_id: ObjectId, reply_to: ObjectId,
                                       content: str, intent: str, intent_reason: str, target_agents: list[str],
                                       metadata: dict[str, Any]) -> Message:
        doc = {"conversation_id": conversation_id, "user_id": user_id, "role": "assistant", "content": content,
               "intent": intent, "intent_reason": intent_reason, "target_agents": target_agents, "metadata": metadata,
               "created_at": utcnow(), "reply_to": reply_to, "status": "completed"}
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        return Message.model_validate(doc)

    async def create_execution_message(self, user_id: ObjectId, conversation_id: ObjectId, content: str,
                                       metadata: dict[str, Any]) -> Message:
        """Assistant note about an execution outcome that happens outside a chat turn (confirm / cancel).
        Deliberately has no `reply_to`, so it never interferes with idempotent replay of the original request."""
        doc = {"conversation_id": conversation_id, "user_id": user_id, "role": "assistant", "content": content,
               "intent": None, "intent_reason": None, "target_agents": [], "metadata": metadata,
               "created_at": utcnow(), "status": "completed"}
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        return Message.model_validate(doc)

    async def get_by_client_request_id(self, user_id: ObjectId, conversation_id: ObjectId, client_request_id: str) -> Message | None:
        if not client_request_id:
            return None
        doc = await self._col.find_one({"conversation_id": conversation_id, "user_id": user_id, "role": "user",
                                        "client_request_id": client_request_id})
        return Message.model_validate(doc) if doc else None

    async def get_reply(self, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId) -> Message | None:
        doc = await self._col.find_one({"conversation_id": conversation_id, "user_id": user_id, "role": "assistant",
                                        "reply_to": user_message_id})
        return Message.model_validate(doc) if doc else None

    async def set_status(self, user_id: ObjectId, message_id: ObjectId, status: str) -> None:
        await self._col.update_one({"_id": message_id, "user_id": user_id}, {"$set": {"status": status}})

    async def list_page(self, user_id: ObjectId, conversation_id: ObjectId, *, limit: int,
                        before: ObjectId | None) -> tuple[list[Message], bool]:
        """Newest-first fetch of `limit` messages older than `before`; returned oldest-first."""
        query: dict[str, Any] = {"conversation_id": conversation_id, "user_id": user_id}
        if before:
            query["_id"] = {"$lt": before}
        docs = await self._col.find(query).sort("_id", -1).limit(limit + 1).to_list(length=limit + 1)
        has_more = len(docs) > limit
        return [Message.model_validate(d) for d in reversed(docs[:limit])], has_more

    async def recent(self, user_id: ObjectId, conversation_id: ObjectId, limit: int,
                     exclude_id: ObjectId | None = None) -> list[Message]:
        """Most recent completed-conversation messages (oldest first), excluding the in-flight user message."""
        query: dict[str, Any] = {"conversation_id": conversation_id, "user_id": user_id}
        if exclude_id:
            query["_id"] = {"$ne": exclude_id}
        docs = await self._col.find(query).sort("_id", -1).limit(limit).to_list(length=limit)
        return [Message.model_validate(d) for d in reversed(docs)]

    async def between(self, user_id: ObjectId, conversation_id: ObjectId, *, after: ObjectId | None,
                      before: ObjectId, limit: int) -> list[Message]:
        """Messages with after < _id < before, oldest first; used to build rolling summaries."""
        id_range: dict[str, Any] = {"$lt": before}
        if after:
            id_range["$gt"] = after
        docs = await self._col.find({"conversation_id": conversation_id, "user_id": user_id, "_id": id_range}) \
            .sort("_id", 1).limit(limit).to_list(length=limit)
        return [Message.model_validate(d) for d in docs]

    async def count(self, user_id: ObjectId, conversation_id: ObjectId) -> int:
        return await self._col.count_documents({"conversation_id": conversation_id, "user_id": user_id})

    # --- execution failures (separate from the transcript) ---
    async def record_failure(self, *, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId,
                             error_code: str, error_type: str, detail: str, node: str | None) -> ExecutionFailure:
        doc = {"user_id": user_id, "conversation_id": conversation_id, "user_message_id": user_message_id,
               "error_code": error_code, "error_type": error_type, "detail": detail[:1000], "node": node,
               "created_at": utcnow()}
        result = await self._failures.insert_one(doc)
        doc["_id"] = result.inserted_id
        return ExecutionFailure.model_validate(doc)

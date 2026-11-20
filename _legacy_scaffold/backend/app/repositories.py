from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase


def oid(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise ValueError("Invalid identifier")
    return ObjectId(value)


class Repository:
    def __init__(self, database: AsyncIOMotorDatabase):
        self.db = database

    async def find_user_by_email(self, email: str) -> dict | None:
        return await self.db.users.find_one({"email": email.lower().strip()})

    async def create_user(self, full_name: str, email: str, password_hash: str) -> dict:
        now = datetime.now(timezone.utc)
        document = {"full_name": full_name.strip(), "email": email.lower().strip(), "password_hash": password_hash,
                    "is_active": True, "is_verified": False, "created_at": now, "updated_at": now}
        result = await self.db.users.insert_one(document)
        document["_id"] = result.inserted_id
        return document

    async def create_conversation(self, user_id: str, title: str) -> dict:
        now = datetime.now(timezone.utc)
        document = {"user_id": user_id, "title": title, "status": "active", "created_at": now,
                    "updated_at": now, "last_message_at": None}
        result = await self.db.conversations.insert_one(document)
        document["_id"] = result.inserted_id
        return document

    async def get_conversation(self, conversation_id: str, user_id: str) -> dict | None:
        return await self.db.conversations.find_one({"_id": oid(conversation_id), "user_id": user_id})

    async def list_conversations(self, user_id: str, limit: int = 50) -> list[dict]:
        cursor = self.db.conversations.find({"user_id": user_id}).sort("updated_at", -1).limit(limit)
        return await cursor.to_list(length=limit)

    async def add_message(self, document: dict) -> str:
        result = await self.db.messages.insert_one(document)
        await self.db.conversations.update_one({"_id": oid(document["conversation_id"]), "user_id": document["user_id"]},
                                               {"$set": {"updated_at": document["created_at"], "last_message_at": document["created_at"]}})
        return str(result.inserted_id)

    async def recent_messages(self, conversation_id: str, user_id: str, limit: int = 20) -> list[dict]:
        cursor = self.db.messages.find({"conversation_id": conversation_id, "user_id": user_id}).sort("created_at", -1).limit(limit)
        messages = await cursor.to_list(length=limit)
        return list(reversed(messages))

    async def messages(self, conversation_id: str, user_id: str, limit: int = 100) -> list[dict]:
        cursor = self.db.messages.find({"conversation_id": conversation_id, "user_id": user_id}).sort("created_at", 1).limit(limit)
        return await cursor.to_list(length=limit)

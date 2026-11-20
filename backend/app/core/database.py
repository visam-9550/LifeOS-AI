"""MongoDB access via PyMongo's native async API (Motor is deprecated)."""
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings


class Database:
    """Thin wrapper exposing the collections used by the app (easy to fake in tests)."""

    def __init__(self, db: AsyncDatabase, client: AsyncMongoClient | None = None) -> None:
        self._db = db
        self._client = client
        self.users = db["users"]
        self.conversations = db["conversations"]
        self.messages = db["messages"]
        self.sessions = db["sessions"]
        self.execution_failures = db["execution_failures"]

    async def ping(self) -> None:
        await self._db.command("ping")

    async def ensure_indexes(self) -> None:
        await self.users.create_index("email", unique=True, name="uniq_email")
        await self.conversations.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)], name="user_updated")
        await self.conversations.create_index([("user_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
                                              name="user_status_updated")
        await self.messages.create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)], name="conv_created")
        await self.messages.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")
        # Idempotency safety net for retried sends (only documents that carry a client_request_id).
        await self.messages.create_index([("conversation_id", ASCENDING), ("client_request_id", ASCENDING)],
                                         unique=True, name="uniq_client_request",
                                         partialFilterExpression={"client_request_id": {"$type": "string"}})
        await self.sessions.create_index("token_hash", unique=True, name="uniq_token_hash")
        await self.sessions.create_index("user_id", name="session_user")
        await self.sessions.create_index("expires_at", expireAfterSeconds=0, name="ttl_expires")
        await self.execution_failures.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()


def create_database(settings: Settings) -> Database:
    client = AsyncMongoClient(settings.mongodb_url, tz_aware=True, serverSelectionTimeoutMS=4000)
    return Database(client[settings.mongodb_database], client)

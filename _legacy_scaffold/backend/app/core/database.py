from collections.abc import AsyncIterator

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import get_settings

_client: AsyncIOMotorClient | None = None


async def connect_database() -> None:
    global _client
    settings = get_settings()
    _client = AsyncIOMotorClient(settings.mongodb_url, serverSelectionTimeoutMS=3000)
    await _client.admin.command("ping")
    database = _client[settings.mongodb_database]
    await database.users.create_index("email", unique=True)
    await database.conversations.create_index([("user_id", 1), ("updated_at", -1)])
    await database.messages.create_index([("conversation_id", 1), ("created_at", 1)])
    await database.messages.create_index([("user_id", 1), ("created_at", -1)])


async def close_database() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def get_database() -> AsyncIOMotorDatabase:
    if _client is None:
        raise RuntimeError("Database is not connected")
    return _client[get_settings().mongodb_database]


async def database_lifespan() -> AsyncIterator[None]:
    await connect_database()
    try:
        yield
    finally:
        await close_database()


"""Provider connection status (email, calendar, ...). Phase 3 supplies real implementations backed by
`integration_connections`. Until then nothing is connected and provider-backed tools report that honestly."""
from typing import Protocol

from bson import ObjectId


class ProviderStatus(Protocol):
    async def is_connected(self, user_id: ObjectId, provider: str) -> bool: ...


class NoProvidersConnected:
    async def is_connected(self, user_id: ObjectId, provider: str) -> bool:
        return False

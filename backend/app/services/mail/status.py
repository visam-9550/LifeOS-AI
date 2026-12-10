"""Real `ProviderStatus` for the permission engine and the tool executor (replaces the always-"not connected" default for email)."""
from bson import ObjectId

from app.calendar.google import calendar_access
from app.mail.repositories import ConnectionRepository


class EmailProviderStatus:
    """`is_connected(user, "email")` is true while the user has at least one account that is active OR needs re-authorisation.

    A needs-reauth account counts as connected on purpose: the tool then runs and reports the precise problem ("reconnect your account")
    instead of the misleading "email is not connected". `calendar` is connected when a Google account granted Calendar and the user has not
    switched it off. Other providers are reported as not connected."""

    def __init__(self, connections: ConnectionRepository) -> None:
        self._connections = connections

    async def is_connected(self, user_id: ObjectId, provider: str) -> bool:
        if provider == "email":
            return bool(await self._connections.usable(user_id))
        if provider == "calendar":
            return any(d.get("provider") == "gmail" and d.get("calendar_enabled") is not False and calendar_access(d.get("scopes", [])) != "none"
                       for d in await self._connections.usable(user_id))
        return False

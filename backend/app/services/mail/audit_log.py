"""Email audit trail (`email_execution_logs`): WHAT happened, to which account, how it ended and how long it took.

Records ids, the action, the provider response status class, latency and an error category. It NEVER records subjects, bodies,
addresses, tokens or attachment names: an audit trail must not become a second copy of the mailbox.
"""
import time
from contextlib import asynccontextmanager
from typing import Any

from bson import ObjectId

from app.core.errors import AppError
from app.core.logging import audit
from app.mail.providers.base import AccountRef
from app.repositories.owned import OwnedRepository

ID_FIELDS = ("message_id", "thread_id", "draft_id", "execution_id", "attachment_id")


class MailAudit:
    def __init__(self, logs: OwnedRepository) -> None:
        self._logs = logs

    @asynccontextmanager
    async def track(self, user_id: ObjectId, action: str, account: AccountRef | None = None, **ids: str | None):
        """Time and record one operation. The block's exception (if any) is recorded as an error category and re-raised unchanged."""
        started = time.monotonic()
        entry: dict[str, Any] = {"action": action, "provider": "gmail", "account": account.email if account else None,
                                 "connection_id": ObjectId(account.connection_id) if account and account.connection_id else None,
                                 **{k: v for k, v in ids.items() if k in ID_FIELDS and v}}
        info: dict[str, Any] = {}
        try:
            yield info  # the block may add e.g. result counts: {"count": 12}
        except Exception as exc:
            entry.update(status="failed", error_category=exc.code if isinstance(exc, AppError) else type(exc).__name__)
            raise
        else:
            entry.update(status="ok", error_category=None)
        finally:
            entry["latency_ms"] = int((time.monotonic() - started) * 1000)
            entry.update({k: v for k, v in info.items() if isinstance(v, (int, float, bool))})
            try:
                await self._logs.insert(user_id, entry)
            except Exception:  # noqa: BLE001  (auditing must never break the operation it describes)
                pass
            audit("email_operation", user_id=str(user_id), action=action, status=entry.get("status"), error_category=entry.get("error_category"),
                  latency_ms=entry["latency_ms"], connection_id=str(entry["connection_id"]) if entry.get("connection_id") else None)

    async def history(self, user_id: ObjectId, *, limit: int = 50, action: str | None = None) -> list[dict[str, Any]]:
        return await self._logs.list(user_id, {"action": action} if action else None, limit=limit)

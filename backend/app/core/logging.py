"""Logging setup plus a structured audit logger for security-relevant events."""
import json
import logging
from datetime import datetime, timezone

from app.utils.request_context import get_request_id

_audit = logging.getLogger("lifeos.audit")


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def audit(event: str, *, user_id: str | None = None, **fields: object) -> None:
    """Emit one JSON audit line. Never pass passwords, tokens or message content."""
    _audit.info(json.dumps({"event": event, "user_id": user_id, "request_id": get_request_id(),
                            "at": datetime.now(timezone.utc).isoformat(), **fields}, default=str))

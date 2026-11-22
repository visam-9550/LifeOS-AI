"""Logging setup plus a structured audit logger for security-relevant events."""
import json
import logging
import re
from datetime import datetime, timezone

from app.utils.request_context import get_request_id

_audit = logging.getLogger("lifeos.audit")

# Secrets that travel in a URL query string: the OAuth authorization code and state, and tokens. Access logs print the whole URL.
_SECRET_QUERY = re.compile(r"(?i)([?&](?:code|state|access_token|refresh_token|id_token|client_secret|token)=)[^&\s\"']+")
_NOISY_URL_LOGGERS = ("uvicorn.access", "httpx", "httpcore")


class RedactSecretsFilter(logging.Filter):
    """Replaces secret query-string values in a log line with [redacted] before any handler sees it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a malformed log call must never break logging
            return True
        redacted = _SECRET_QUERY.sub(r"\1[redacted]", message)
        if redacted != message:
            record.msg, record.args = redacted, ()
        return True


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for name in _NOISY_URL_LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactSecretsFilter) for f in logger.filters):  # idempotent: configure_logging runs once per app instance
            logger.addFilter(RedactSecretsFilter())


def audit(event: str, *, user_id: str | None = None, **fields: object) -> None:
    """Emit one JSON audit line. Never pass passwords, tokens or message content."""
    _audit.info(json.dumps({"event": event, "user_id": user_id, "request_id": get_request_id(),
                            "at": datetime.now(timezone.utc).isoformat(), **fields}, default=str))

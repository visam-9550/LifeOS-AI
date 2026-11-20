"""Execution defaults for tools, derived from central settings."""
from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class ToolDefaults:
    timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float

    @classmethod
    def from_settings(cls, settings: Settings) -> "ToolDefaults":
        return cls(settings.tool_default_timeout_seconds, settings.tool_max_retries, settings.tool_retry_backoff_seconds)

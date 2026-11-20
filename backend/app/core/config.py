"""Application settings, loaded from environment variables / `.env`."""
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    secret_key: str = Field(min_length=32)

    mongodb_url: str = "mongodb://localhost:27017"
    mongodb_database: str = "lifeos"

    # --- LLM provider (backend only; never sent to the browser) ---
    llm_provider: Literal["openai", "gemini"] = "openai"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    google_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    llm_timeout_seconds: float = 45.0
    llm_temperature: float = 0.3

    # --- HTTP / cookies ---
    frontend_origin: str = "http://localhost:3000"  # comma-separated list allowed
    cookie_secure: bool = False
    cookie_domain: str | None = None
    max_request_bytes: int = 64 * 1024

    # --- Sessions ---
    access_token_ttl_minutes: int = 15
    refresh_ttl_hours_session: int = 12  # without "remember me"
    refresh_ttl_days_remember: int = 30  # with "remember me"

    # --- Conversation context ---
    history_max_messages: int = 20
    history_token_budget: int = 3000
    max_message_chars: int = 8000
    context_summarization_enabled: bool = True

    # --- Rate limits (per minute, per user or IP; in-memory, single process) ---
    rate_limit_enabled: bool = True
    rate_limit_chat_per_minute: int = 20
    rate_limit_classify_per_minute: int = 20
    rate_limit_login_per_minute: int = 10
    rate_limit_register_per_minute: int = 5

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]

    @property
    def llm_configured(self) -> bool:
        key = self.openai_api_key if self.llm_provider == "openai" else self.google_api_key
        return bool(key and key.get_secret_value().strip())

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.app_env == "production":
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.secret_key.startswith("replace-with"):
                raise ValueError("SECRET_KEY must be changed from the example value")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

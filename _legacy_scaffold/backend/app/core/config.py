from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    secret_key: str = Field(min_length=32)
    mongodb_url: str = "mongodb://localhost:27017"
    mongodb_database: str = "lifeos"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False
    session_ttl_seconds: int = 60 * 60 * 24 * 7
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


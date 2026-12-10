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
    # After a conversational reply, a short extra model call suggests follow-up questions / next steps (off = no suggestions for chat replies).
    assistant_follow_ups: bool = True
    # Reminder delivery: a background loop turns due reminders (and timed tasks) into in-app notifications.
    reminder_delivery_enabled: bool = True
    reminder_poll_seconds: float = 30.0
    assistant_follow_up_timeout_seconds: float = 12.0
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

    # --- Module 2: specialist execution ---
    execution_enabled: bool = True
    disabled_agents: str = ""  # comma-separated Intent names, e.g. "EMAIL,SHOPPING"
    execution_confirmation_ttl_seconds: int = Field(default=900, ge=30)
    execution_max_steps: int = Field(default=8, ge=1, le=20)
    tool_default_timeout_seconds: float = Field(default=15.0, gt=0)
    tool_max_retries: int = Field(default=2, ge=0, le=5)
    tool_retry_backoff_seconds: float = Field(default=0.5, ge=0)
    rate_limit_execution_per_minute: int = 30

    # --- Research agent (live web search) ---
    # auto: Tavily when TAVILY_API_KEY is set, otherwise OpenAI's web search tool when the OpenAI key is set, otherwise research is unavailable.
    research_search_provider: Literal["auto", "openai", "tavily", "none"] = "auto"
    research_search_model: str = "gpt-4o-mini"  # model that runs OpenAI web searches
    tavily_api_key: SecretStr | None = None
    research_search_timeout_seconds: float = Field(default=45.0, gt=0)  # one search call
    research_tool_timeout_seconds: float = Field(default=180.0, gt=0)  # a whole research run (plan + searches + report)
    research_max_sources: int = Field(default=12, ge=3, le=30)
    research_fetch_max_bytes: int = Field(default=2_000_000, ge=10_000)
    rate_limit_research_per_minute: int = 6

    # --- Module 5: email ---
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_oauth_redirect_uri: str = "http://localhost:8000/api/v1/email/oauth/gmail/callback"
    email_encryption_keys: SecretStr | None = None  # comma-separated Fernet keys; the FIRST encrypts, all decrypt (rotation). Unset: derived from secret_key (dev only)
    email_max_accounts: int = Field(default=3, ge=1, le=10)
    email_oauth_state_ttl_seconds: int = Field(default=600, ge=60, le=1800)
    email_page_size: int = Field(default=20, ge=1, le=50)
    email_search_max_pages: int = Field(default=5, ge=1, le=20)  # hard cap on how much one request may pull from the provider
    email_thread_max_messages: int = Field(default=30, ge=1, le=100)
    email_body_max_chars: int = Field(default=12000, ge=1000, le=60000)  # per message, what is kept and what the model may see
    email_max_recipients: int = Field(default=20, ge=1, le=100)
    email_attachment_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)  # total outgoing attachment size
    email_attachment_read_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)  # largest received attachment we will read
    email_attachment_storage_dir: str = "data/email_attachments"
    email_http_timeout_seconds: float = Field(default=20.0, gt=0)
    email_send_timeout_seconds: float = Field(default=30.0, gt=0)
    email_followup_days: int = Field(default=3, ge=1, le=60)
    email_llm_enabled: bool = True
    email_clamav_host: str | None = None  # optional ClamAV daemon: uploaded attachments are scanned before they are accepted (fail closed if it is down)
    email_clamav_port: int = Field(default=3310, ge=1, le=65535)
    email_max_attachments: int = Field(default=5, ge=1, le=20)
    email_categories: str = "important,work,personal,finance,promotions,updates,meetings,follow_ups,notifications,other"  # comma separated; "other" is always valid

    # --- Module 4: learning (every threshold is explicit and configurable; the LLM never decides a score) ---
    assessment_min_results: int = Field(default=6, ge=1)  # answers needed before any verified level is shown
    assessment_min_assessments: int = Field(default=2, ge=1)  # one quiz is never treated as mastery
    assessment_pass_score: float = Field(default=0.7, gt=0, le=1)
    knowledge_gap_score: float = Field(default=0.5, gt=0, le=1)
    adaptive_advance_score: float = Field(default=0.8, gt=0, le=1)
    adaptive_practice_score: float = Field(default=0.6, gt=0, le=1)
    adaptive_repeat_score: float = Field(default=0.4, gt=0, le=1)
    # --- Module 4: documents / RAG ---
    rag_storage_dir: str = "data/learning_docs"
    rag_max_upload_bytes: int = Field(default=2 * 1024 * 1024, ge=1024)
    rag_max_documents_per_user: int = Field(default=50, ge=1)
    rag_chunk_chars: int = Field(default=1200, ge=200, le=8000)
    rag_chunk_overlap: int = Field(default=150, ge=0, le=1000)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_min_score: float = Field(default=0.15, ge=0, le=1)
    embedding_provider: str = "auto"  # auto | openai | hash   (hash = offline, no semantic quality; for dev and tests)
    embedding_model: str = "text-embedding-3-small"
    qdrant_url: str | None = None  # production: a Qdrant server. Empty: embedded local storage at qdrant_path
    qdrant_path: str = "data/qdrant"  # ":memory:" keeps vectors in RAM (tests)
    qdrant_collection_prefix: str = "lifeos_chunks"

    # --- Module 3: statement uploads ---
    statement_storage_dir: str = "data/statements"  # outside any web root; mount a volume here in production
    statement_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    statement_max_rows: int = Field(default=5000, ge=1, le=20000)

    @property
    def disabled_agent_set(self) -> set[str]:
        return {a.strip().upper() for a in self.disabled_agents.split(",") if a.strip()}

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]

    @property
    def llm_configured(self) -> bool:
        key = self.openai_api_key if self.llm_provider == "openai" else self.google_api_key
        return bool(key and key.get_secret_value().strip())

    @model_validator(mode="after")
    def _known_agents(self) -> "Settings":
        from app.schemas.intent import Intent  # local import keeps config free of schema imports at load time
        unknown = self.disabled_agent_set - {i.value for i in Intent}
        if unknown:
            raise ValueError(f"DISABLED_AGENTS contains unknown agents: {sorted(unknown)}")
        return self

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.app_env == "production":
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if self.secret_key.startswith("replace-with"):
                raise ValueError("SECRET_KEY must be changed from the example value")
            if self.google_oauth_client_id and not self.email_encryption_keys:
                raise ValueError("EMAIL_ENCRYPTION_KEYS must be set in production when Google OAuth is configured (email tokens must not depend on SECRET_KEY)")
            if self.google_oauth_client_id and not self.google_oauth_redirect_uri.startswith("https://"):
                raise ValueError("GOOGLE_OAUTH_REDIRECT_URI must be an https URL in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

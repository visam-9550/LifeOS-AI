"""FastAPI application factory."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import assistant, auth, conversations, executions, finance, finance_analytics, learning, learning_assess, learning_path, learning_rag, learning_career, email, calendar, memories, notifications, planner, research, shopping, statements, users
from app.core.config import Settings, get_settings
from app.core.event_loop import quiet_disconnect_errors
from app.services import planner_service as planner_service_module
from app.core.database import Database, create_database
from app.core.tracing import tracing_status
from app.core.errors import error_body, register_exception_handlers
from app.core.logging import configure_logging
from app.dependencies.container import build_container
from app.middleware.asgi import RequestContextMiddleware, RequestSizeLimitMiddleware
from app.services.llm_service import LLMProvider

logger = logging.getLogger("lifeos.app")
DB_CONNECT_ATTEMPTS = 8


async def _connect_with_retry(db: Database) -> None:
    """MongoDB may still be starting (docker compose); retry before giving up with a clear error."""
    for attempt in range(1, DB_CONNECT_ATTEMPTS + 1):
        try:
            await db.ping()
            await db.ensure_indexes()
            return
        except Exception as exc:
            logger.warning("MongoDB not ready (%d/%d): %s", attempt, DB_CONNECT_ATTEMPTS, type(exc).__name__)
            if attempt == DB_CONNECT_ATTEMPTS:
                raise RuntimeError("Could not connect to MongoDB. Check MONGODB_URL and that the server is running.") from exc
            await asyncio.sleep(2)


def create_app(settings: Settings | None = None, *, db: Database | None = None, llm: LLMProvider | None = None) -> FastAPI:
    """`db` and `llm` can be injected (tests); otherwise they are built from settings."""
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        quiet_disconnect_errors()  # Windows: a client dropping a connection is not an error worth a traceback
        database = db or create_database(settings)
        await _connect_with_retry(database)
        if not settings.llm_configured:
            logger.warning("LLM provider '%s' has no API key: AI endpoints will return llm_not_configured.",
                           settings.llm_provider)
        tracing = tracing_status()
        if tracing.problem:
            logger.warning(tracing.problem)
        elif tracing.enabled:
            logger.warning("LangSmith tracing is ON (project '%s'): prompts, including financial data, are sent to LangSmith.", tracing.project)
        container = build_container(settings, database, llm)
        app.state.container = container
        planner_service_module.REMINDER_DELIVERY_ACTIVE = settings.reminder_delivery_enabled  # no "not active yet" notice once delivery runs
        container.reminder_scheduler.start()
        yield
        await container.reminder_scheduler.stop()
        await container.title_service.drain()
        await container.learning.store.close()
        await container.mail.http.aclose()
        await container.research.close()
        await database.close()

    app = FastAPI(title="LifeOS AI API", version="1.0.0", lifespan=lifespan,
                  docs_url=None if settings.app_env == "production" else "/docs",
                  redoc_url=None, openapi_url=None if settings.app_env == "production" else "/openapi.json")
    register_exception_handlers(app)

    # add_middleware: last added is outermost. Order outward: CORS -> size limit -> request context.
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Content-Type", "X-CSRF-Token"])
    # Statement upload is the only route allowed a large body (file + multipart overhead); everything else keeps the small limit.
    app.add_middleware(RequestSizeLimitMiddleware, max_bytes=settings.max_request_bytes,
                       overrides={"/api/v1/finance/statements": settings.statement_max_bytes + 64 * 1024,
                                  "/api/v1/learning/documents": settings.rag_max_upload_bytes + 64 * 1024},
                       pattern_overrides={r"/api/v1/email/drafts/[0-9a-f]{24}/attachments": settings.email_attachment_max_bytes + 64 * 1024})
    app.add_middleware(RequestContextMiddleware)

    for module in (auth, users, conversations, assistant, executions, planner, finance, finance_analytics, statements, memories, learning, learning_assess, learning_path, learning_rag, learning_career, email, calendar, notifications, research, shopping):
        app.include_router(module.router, prefix="/api/v1")

    @app.get("/health", tags=["health"])
    async def liveness() -> JSONResponse:
        """Liveness + database reachability (used by Docker healthchecks)."""
        try:
            await app.state.container.db.ping()
        except Exception:
            return JSONResponse(status_code=503, content=error_body("database_unavailable", "Database unavailable."))
        return JSONResponse({"status": "ok"})

    return app


def app_factory() -> FastAPI:  # `uvicorn app.main:app_factory --factory`
    return create_app()


try:
    app = create_app()
except Exception as exc:  # e.g. missing SECRET_KEY at import time: keep the message readable
    logging.getLogger("lifeos.app").error("Application configuration error: %s", exc)
    raise

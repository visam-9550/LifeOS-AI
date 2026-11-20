"""Typed application errors and the centralized exception handlers.

Every error returned to a client has the same shape:
    {"error": {"code": str, "message": str, "request_id": str | None, "details": list | None}}
Raw exception text and stack traces are logged server-side only.
"""
import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.utils.request_context import get_request_id

logger = logging.getLogger("lifeos.errors")


class AppError(Exception):
    status_code = 500
    code = "internal_error"
    message = "Something went wrong. Please try again."

    def __init__(self, message: str | None = None, *, details: list[dict[str, Any]] | None = None,
                 headers: dict[str, str] | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details
        self.headers = headers


class AuthenticationError(AppError):
    status_code, code, message = 401, "unauthorized", "Authentication required."


class TokenExpiredError(AuthenticationError):
    code, message = "token_expired", "Your session has expired."


class InvalidCredentialsError(AuthenticationError):
    code, message = "invalid_credentials", "Email or password is incorrect."


class AccountDisabledError(AppError):
    status_code, code, message = 403, "account_disabled", "This account is disabled."


class CSRFError(AppError):
    status_code, code, message = 403, "csrf_failed", "Security token missing or invalid. Refresh the page and try again."


class NotFoundError(AppError):
    status_code, code, message = 404, "not_found", "Resource not found."


class ConversationNotFoundError(NotFoundError):
    code, message = "conversation_not_found", "Conversation not found."


class EmailAlreadyExistsError(AppError):
    status_code, code, message = 409, "email_exists", "An account with this email already exists."


class RequestInProgressError(AppError):
    status_code, code, message = 409, "request_in_progress", "A request for this conversation is already being processed."


class InvalidIdentifierError(AppError):
    status_code, code, message = 422, "invalid_id", "Invalid identifier."


class PayloadTooLargeError(AppError):
    status_code, code, message = 413, "payload_too_large", "Request body is too large."


class RateLimitError(AppError):
    status_code, code, message = 429, "rate_limited", "Too many requests. Please slow down."


class LLMNotConfiguredError(AppError):
    status_code, code = 503, "llm_not_configured"
    message = "The AI provider is not configured. Set the provider API key in backend/.env."


class LLMTimeoutError(AppError):
    status_code, code, message = 504, "llm_timeout", "The AI provider took too long to respond. Please retry."


class LLMProviderError(AppError):
    status_code, code, message = 502, "llm_provider_error", "The AI provider failed. Please retry."


class InvalidLLMOutputError(AppError):
    status_code, code, message = 502, "invalid_llm_output", "The AI returned an unusable response. Please retry."


class DatabaseUnavailableError(AppError):
    status_code, code, message = 503, "database_unavailable", "The database is temporarily unavailable."


class WorkflowError(AppError):
    status_code, code, message = 500, "assistant_workflow_failed", "The assistant could not process this request."


def error_body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "request_id": get_request_id(), "details": details}}


def _respond(status: int, code: str, message: str, details=None, headers=None) -> JSONResponse:
    return JSONResponse(status_code=status, content=error_body(code, message, details), headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return _respond(exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Only location + message are returned; submitted values (e.g. passwords) are never echoed.
        details = [{"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")),
                    "message": str(e["msg"]).removeprefix("Value error, ")} for e in exc.errors()]
        first = details[0]["message"] if details else "Invalid request."
        return _respond(422, "validation_error", first, details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _respond(exc.status_code, code, str(exc.detail) if exc.status_code < 500 else "Server error.")

    @app.exception_handler(ServerSelectionTimeoutError)
    @app.exception_handler(ConnectionFailure)
    async def _db(_: Request, exc: Exception) -> JSONResponse:
        logger.error("database unavailable: %s", type(exc).__name__)
        return _respond(503, DatabaseUnavailableError.code, DatabaseUnavailableError.message)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error", exc_info=exc)
        return _respond(500, "internal_error", AppError.message)

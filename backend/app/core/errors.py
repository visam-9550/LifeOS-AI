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


# ---------------------------------------------------------------- Module 2: execution errors
class ExecutionError(AppError):
    """Base for specialist-agent execution failures. `user_error` separates "fix your request" from system faults."""
    status_code, code, message = 422, "execution_failed", "The requested operation could not be completed."
    user_error = False


class AgentNotFoundError(ExecutionError):
    status_code, code, message, user_error = 404, "agent_not_found", "That capability is not available.", True


class AgentDisabledError(ExecutionError):
    status_code, code, message, user_error = 409, "agent_disabled", "That capability is currently disabled.", True


class UnsupportedActionError(ExecutionError):
    status_code, code, message, user_error = 422, "unsupported_action", "I can't perform that operation yet.", True


class InvalidExecutionPlanError(ExecutionError):
    status_code, code, message = 422, "invalid_execution_plan", "I couldn't turn that request into a safe plan."


class MissingRequiredEntityError(ExecutionError):
    status_code, code, message, user_error = 422, "missing_required_entity", "More details are needed to do that.", True


class AuthorizationFailedError(ExecutionError):
    status_code, code, message, user_error = 403, "authorization_failed", "You are not authorized to run this operation.", True


class ConfirmationRequiredError(ExecutionError):
    status_code, code, message, user_error = 409, "confirmation_required", "This operation needs your confirmation first.", True


class ConfirmationExpiredError(ExecutionError):
    status_code, code, message, user_error = 410, "confirmation_expired", "This confirmation has expired. Please ask again.", True


class ToolNotFoundError(ExecutionError):
    status_code, code, message = 404, "tool_not_found", "The required tool is not available."


class ToolValidationError(ExecutionError):
    status_code, code, message, user_error = 422, "tool_validation_failed", "Some details of the request are invalid.", True


class ToolTimeoutError(ExecutionError):
    status_code, code, message = 504, "tool_timeout", "The operation took too long and was stopped."


class ProviderNotConnectedError(ExecutionError):
    status_code, code, message, user_error = 409, "provider_not_connected", "The required service is not connected.", True


class ProviderError(ExecutionError):
    status_code, code, message = 502, "provider_error", "The external service failed."


class ExecutionFailedError(ExecutionError):
    status_code, code, message = 500, "execution_failed", "The operation failed."


class PartialExecutionFailureError(ExecutionError):
    status_code, code, message = 500, "partial_execution_failure", "Some parts of the request could not be completed."


class ExecutionCancelledError(ExecutionError):
    status_code, code, message, user_error = 409, "execution_cancelled", "This operation was cancelled.", True


class ExecutionNotFoundError(NotFoundError):
    code, message = "execution_not_found", "Execution not found."


class RecordNotFoundError(ExecutionError):
    status_code, code, message, user_error = 404, "record_not_found", "I couldn't find that item.", True


class AmbiguousReferenceError(ExecutionError):
    status_code, code, message, user_error = 409, "ambiguous_reference", "More than one item matches. Please be more specific.", True


class SensitiveDataError(ExecutionError):
    status_code, code, message, user_error = 422, "sensitive_data_rejected", "I won't store sensitive data such as passwords, card numbers or keys.", True


class MemoryConflictError(ExecutionError):
    status_code, code, message, user_error = 409, "memory_conflict", "That conflicts with something already saved.", True


class PossibleDuplicateError(ExecutionError):
    status_code, code, message, user_error = 409, "possible_duplicate", "This looks like a transaction you already recorded.", True


class AmbiguousCategoryError(ExecutionError):
    status_code, code, message, user_error = 422, "ambiguous_category", "I am not sure which category fits.", True


class CategoryInUseError(ExecutionError):
    status_code, code, message, user_error = 409, "category_in_use", "That category is still in use.", True


class ProfileNotFoundError(ExecutionError):
    status_code, code, message, user_error = 404, "learning_profile_not_found", "You don't have a learning profile yet. Create one first.", True


class ProfileExistsError(ExecutionError):
    status_code, code, message, user_error = 409, "learning_profile_exists", "You already have a learning profile. Update it instead.", True


class ProfileConflictError(ExecutionError):
    status_code, code, message, user_error = 409, "learning_profile_conflict", "Your profile changed at the same time. Please try again.", True


class AssessmentSubmittedError(ExecutionError):
    status_code, code, message, user_error = 409, "assessment_already_submitted", "That assessment was already submitted. Start a new one to try again.", True


class LearningConflictError(ExecutionError):
    status_code, code, message, user_error = 409, "learning_conflict", "That changed at the same time. Please try again.", True


class DocumentError(ExecutionError):
    status_code, code, message, user_error = 422, "document_rejected", "That document could not be used.", True


class EmailNotConfiguredError(AppError):
    status_code, code, message = 503, "email_provider_not_configured", "Email is not set up on this server yet (no Google OAuth client is configured)."


class EmailOAuthStateError(AppError):
    status_code, code, message = 400, "email_oauth_invalid_state", "That sign-in link is invalid or expired. Start connecting your account again."


class EmailReauthRequiredError(ExecutionError):
    status_code, code, message, user_error = 409, "email_reauth_required", "Your email connection expired or was revoked. Reconnect the account to continue.", True


class EmailScopeError(ExecutionError):
    status_code, code, message, user_error = 403, "email_scope_missing", "This account was connected without permission for that. Reconnect it and allow it.", True


class EmailProviderUnavailableError(ExecutionError):
    status_code, code, message = 502, "email_provider_unavailable", "The email provider could not be reached. Nothing was changed. Please try again."


class EmailRateLimitedError(ExecutionError):
    status_code, code, message = 429, "email_provider_rate_limited", "The email provider is limiting requests. Please wait a moment and try again."


class EmailSendUnknownError(ExecutionError):
    status_code, code, message = 502, "email_send_outcome_unknown", "The send request may or may not have gone through. It was NOT retried: check your Sent folder."


class EmailAccountError(ExecutionError):
    status_code, code, message, user_error = 422, "email_account_unusable", "I could not pick an email account for that.", True


class EmailStateError(ExecutionError):
    status_code, code, message, user_error = 409, "email_draft_state", "That draft is not in a state where this can be done.", True


class CalendarNotConfiguredError(AppError):
    status_code, code, message = 503, "calendar_not_configured", "Calendar is not set up on this server yet (no Google OAuth client is configured)."


class CalendarReauthRequiredError(ExecutionError):
    status_code, code, message, user_error = 409, "calendar_reauth_required", "Your Google connection expired or was revoked. Reconnect Google Calendar to continue.", True


class CalendarScopeError(ExecutionError):
    status_code, code, message, user_error = 403, "calendar_scope_missing", "Google Calendar was connected without permission for that. Reconnect it and allow editing.", True


class CalendarUnavailableError(ExecutionError):
    status_code, code, message = 502, "calendar_unavailable", "Google Calendar could not be reached. Nothing was changed. Please try again."


class CalendarRateLimitedError(ExecutionError):
    status_code, code, message = 429, "calendar_rate_limited", "Google Calendar is limiting requests. Please wait a moment and try again."


class CalendarWriteUnknownError(ExecutionError):
    status_code, code, message = 502, "calendar_write_outcome_unknown", "Google Calendar did not confirm the change. It may or may not have been saved: check your calendar before trying again."


# ---------------------------------------------------------------- research
class ResearchNotConfiguredError(AppError):
    status_code, code, message = 503, "research_not_configured", ("Web research is not set up on this server. Add OPENAI_API_KEY (uses OpenAI web search) "
                                                                    "or TAVILY_API_KEY to backend/.env and restart.")


class ResearchProviderError(ExecutionError):
    """One web search failed (network, quota, key). A report survives some failed searches; all failing raises ResearchUnavailableError."""
    status_code, code, message = 502, "research_search_failed", "Web search failed. Please try again."


class ResearchUnavailableError(ExecutionError):
    status_code, code, message = 502, "research_unavailable", "Web search isn't answering right now, so no research was done. Please try again in a minute."


class ResearchFetchError(ExecutionError):
    status_code, code, message, user_error = 422, "research_fetch_failed", "That page could not be read.", True


class ExecutionStateError(ExecutionError):
    status_code, code, message, user_error = 409, "invalid_execution_state", "This operation is not in a state that allows that.", True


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

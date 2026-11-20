"""Tool executor: validate -> claim -> provider check -> timeout/retry -> validate output -> log.

Safety properties:
  * Inputs are re-validated here against the tool's own model (never trust the plan blindly).
  * The (user, execution, step) claim guarantees a step body runs at most once; duplicates get the stored result.
  * Non-idempotent tools are never retried automatically.
  * Raw inputs are never logged (only a digest); unexpected exception text is never returned to users.
"""
import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.errors import (AppError, ExecutionError, ExecutionFailedError, ProviderError, ProviderNotConnectedError,
                             ToolNotFoundError, ToolTimeoutError, ToolValidationError)
from app.repositories.tool_log_repository import ToolLogRepository
from app.schemas.execution import ExecutionStep
from app.tools.providers import ProviderStatus
from app.tools.registry import ToolContext, ToolDefaults, ToolRegistry, ToolSpec

logger = logging.getLogger("lifeos.tools")
RETRYABLE = (ToolTimeoutError, ProviderError)


@dataclass
class ToolOutcome:
    ok: bool
    output: dict[str, Any] | None = None
    summary: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    attempts: int = 0
    latency_ms: int = 0
    reused: bool = False  # True when a previous identical claim already produced this result


def canonical_digest(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _field_errors(exc: ValidationError) -> list[dict[str, str]]:
    # Field + message only; submitted values are never echoed.
    return [{"field": ".".join(str(p) for p in e["loc"]), "message": str(e["msg"])} for e in exc.errors()]


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, logs: ToolLogRepository, providers: ProviderStatus,
                 defaults: ToolDefaults) -> None:
        self._registry = registry
        self._logs = logs
        self._providers = providers
        self._defaults = defaults

    async def run(self, ctx: ToolContext, step: ExecutionStep) -> ToolOutcome:
        spec = self._registry.get_action(step.agent, step.action)
        if spec.name != step.tool_name:
            raise ToolNotFoundError()
        claimed, log = await self._logs.claim(ctx.user_id, ctx.execution_id, ctx.step_id, spec.name,
                                              canonical_digest(step.input))
        if not claimed:
            return self._from_existing(spec, log)
        started = time.perf_counter()
        attempts = 0
        try:
            validated = self._validate_input(spec, step.input)
            if spec.requires_provider and not await self._providers.is_connected(ctx.user_id, spec.requires_provider):
                raise ProviderNotConnectedError(f"{spec.requires_provider.capitalize()} is not connected to your account.")
            output, attempts = await self._invoke(spec, ctx, validated)
        except ExecutionError as exc:
            return await self._fail(log, ctx, spec, exc.code, exc.message, attempts or getattr(exc, "attempts", 1), started)
        except AppError as exc:  # e.g. DB outage surfaced as a typed error by a repository
            return await self._fail(log, ctx, spec, exc.code, exc.message, max(attempts, 1), started)
        except Exception as exc:  # unexpected tool bug: log the type only, return a generic message
            logger.error("tool %s crashed: %s", spec.name, type(exc).__name__)
            return await self._fail(log, ctx, spec, ExecutionFailedError.code, ExecutionFailedError.message,
                                    max(attempts, 1), started)
        latency = int((time.perf_counter() - started) * 1000)
        data = output.model_dump(mode="json")
        summary = spec.render_result(output)
        await self._logs.complete(log.id, ctx.user_id, status="succeeded", attempts=attempts, latency_ms=latency,
                                  output=data)
        return ToolOutcome(True, data, summary, attempts=attempts, latency_ms=latency)

    # ------------------------------------------------------------------ internals
    @staticmethod
    def _validate_input(spec: ToolSpec, raw: dict[str, Any]) -> BaseModel:
        try:
            return spec.input_model.model_validate(raw)
        except ValidationError as exc:
            raise ToolValidationError(details=_field_errors(exc)) from exc

    async def _invoke(self, spec: ToolSpec, ctx: ToolContext, validated: BaseModel) -> tuple[BaseModel, int]:
        timeout = spec.timeout_seconds or self._defaults.timeout_seconds
        retries = (spec.max_retries if spec.max_retries is not None else self._defaults.max_retries) \
            if spec.idempotency != "none" else 0
        attempt = 0
        while True:
            attempt += 1
            try:
                result = await asyncio.wait_for(spec.handler(ctx, validated), timeout=timeout)
                return self._validate_output(spec, result), attempt
            except (TimeoutError, asyncio.TimeoutError):
                error: ExecutionError = ToolTimeoutError()
            except RETRYABLE as exc:
                error = exc
            if attempt > retries:
                error.attempts = attempt  # type: ignore[attr-defined]
                raise error
            await asyncio.sleep(self._defaults.retry_backoff_seconds * (2 ** (attempt - 1)))

    @staticmethod
    def _validate_output(spec: ToolSpec, result: Any) -> BaseModel:
        try:
            if isinstance(result, spec.output_model):
                return result
            return spec.output_model.model_validate(result.model_dump() if isinstance(result, BaseModel) else result)
        except ValidationError as exc:
            logger.error("tool %s returned an invalid output", spec.name)
            raise ExecutionFailedError() from exc

    async def _fail(self, log, ctx: ToolContext, spec: ToolSpec, code: str, message: str, attempts: int,
                    started: float) -> ToolOutcome:
        latency = int((time.perf_counter() - started) * 1000)
        await self._logs.complete(log.id, ctx.user_id, status="failed", attempts=attempts, latency_ms=latency,
                                  error_code=code, error_message=message)
        return ToolOutcome(False, error_code=code, error_message=message, attempts=attempts, latency_ms=latency)

    @staticmethod
    def _from_existing(spec: ToolSpec, log) -> ToolOutcome:
        if log.status == "succeeded" and log.output is not None:
            try:
                summary = spec.render_result(spec.output_model.model_validate(log.output))
            except ValidationError:
                summary = None
            return ToolOutcome(True, log.output, summary, attempts=log.attempts, latency_ms=log.latency_ms or 0, reused=True)
        if log.status == "failed":
            return ToolOutcome(False, error_code=log.error_code, error_message=log.error_message, attempts=log.attempts,
                               reused=True)
        # 'started' with no result: it may have crashed mid-way or still be running. Re-running could duplicate a side effect.
        return ToolOutcome(False, error_code="execution_outcome_unknown",
                           error_message="This step may already be in progress, so it was not repeated.", reused=True)

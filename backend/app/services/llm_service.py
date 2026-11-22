"""LLM provider abstraction.

The rest of the app depends only on the `LLMProvider` protocol, so OpenAI/Gemini (or a test fake)
can be swapped without touching the workflow. All provider failures are mapped to typed AppErrors
and raw provider messages are only logged by type, never returned to clients.
"""
import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any, Protocol, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import (AppError, InvalidLLMOutputError, LLMNotConfiguredError, LLMProviderError,
                             LLMTimeoutError)

logger = logging.getLogger("lifeos.llm")
T = TypeVar("T", bound=BaseModel)
STRUCTURED_ATTEMPTS = 3


class LLMProvider(Protocol):
    async def structured(self, schema: type[T], messages: list[BaseMessage]) -> T: ...
    async def complete(self, messages: list[BaseMessage]) -> str: ...
    def stream(self, messages: list[BaseMessage]) -> AsyncIterator[str]: ...


def _text(content: Any) -> str:
    """Chat model content is a str or a list of content blocks (e.g. Gemini)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b if isinstance(b, str) else str(b.get("text", "")) for b in content if isinstance(b, (str, dict)))
    return ""


def _map_provider_error(exc: Exception) -> AppError:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "timeout" in type(exc).__name__.lower():
        return LLMTimeoutError()
    logger.error("LLM provider error: %s", type(exc).__name__)  # type only: messages may echo request data
    return LLMProviderError()


class LangChainLLM:
    """LLMProvider backed by any LangChain chat model."""

    def __init__(self, model: BaseChatModel, timeout_seconds: float, structured_method: str | None = None) -> None:
        self._model = model
        self._timeout = timeout_seconds
        self._structured_method = structured_method

    async def structured(self, schema: type[T], messages: list[BaseMessage]) -> T:
        kwargs = {"method": self._structured_method} if self._structured_method else {}
        runnable = self._model.with_structured_output(schema, **kwargs)
        name_run = getattr(runnable, "with_config", None)  # readable run names in LangSmith (a no-op unless tracing is on)
        if callable(name_run):
            runnable = name_run({"run_name": f"structured:{schema.__name__}", "tags": ["lifeos"]})
        last_error: Exception | None = None
        for _ in range(STRUCTURED_ATTEMPTS):  # one retry for malformed structured output
            try:
                result = await asyncio.wait_for(runnable.ainvoke(messages), self._timeout)
                if result is None:
                    raise ValueError("empty structured output")
                return result if isinstance(result, schema) else schema.model_validate(result)
            except (ValidationError, OutputParserException, ValueError, TypeError) as exc:
                last_error = exc
                # Field paths and error kinds only: values may contain the user's private text.
                where = [(".".join(str(p) for p in e["loc"]), e["type"]) for e in exc.errors()][:6] if callable(getattr(exc, "errors", None)) else ""
                logger.warning("invalid structured output (%s) %s", type(exc).__name__, where)
            except AppError:
                raise
            except Exception as exc:  # provider / network / timeout
                raise _map_provider_error(exc) from exc
        raise InvalidLLMOutputError() from last_error

    async def complete(self, messages: list[BaseMessage]) -> str:
        try:
            result = await asyncio.wait_for(self._model.ainvoke(messages), self._timeout)
        except AppError:
            raise
        except Exception as exc:
            raise _map_provider_error(exc) from exc
        text = _text(result.content).strip()
        if not text:
            raise InvalidLLMOutputError()
        return text

    async def stream(self, messages: list[BaseMessage]) -> AsyncIterator[str]:
        """Yields text chunks. The timeout applies to each chunk wait, not the whole answer."""
        iterator = self._model.astream(messages).__aiter__()
        produced = False
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(iterator.__anext__(), self._timeout)
                except StopAsyncIteration:
                    break
                text = _text(chunk.content)
                if text:
                    produced = True
                    yield text
        except AppError:
            raise
        except Exception as exc:
            raise _map_provider_error(exc) from exc
        if not produced:
            raise InvalidLLMOutputError()


class UnconfiguredLLM:
    """Used when no API key is set: the app still boots (auth etc. work) and AI calls fail clearly."""

    async def structured(self, schema, messages):
        raise LLMNotConfiguredError()

    async def complete(self, messages):
        raise LLMNotConfiguredError()

    async def stream(self, messages):
        raise LLMNotConfiguredError()
        yield  # pragma: no cover  (makes this an async generator)


def build_llm_service(settings: Settings) -> LLMProvider:
    if not settings.llm_configured:
        return UnconfiguredLLM()
    if settings.llm_provider == "openai":
        from langchain_openai import ChatOpenAI
        model = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key,
                           temperature=settings.llm_temperature, max_retries=1)
        # function_calling avoids OpenAI strict-JSON-schema restrictions on optional/free-form fields.
        return LangChainLLM(model, settings.llm_timeout_seconds, structured_method="function_calling")
    from langchain_google_genai import ChatGoogleGenerativeAI
    model = ChatGoogleGenerativeAI(model=settings.gemini_model, google_api_key=settings.google_api_key,
                                   temperature=settings.llm_temperature, max_retries=1)
    return LangChainLLM(model, settings.llm_timeout_seconds)

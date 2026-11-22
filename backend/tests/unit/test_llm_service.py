"""LangChainLLM wrapper behaviour against stub chat models (no network)."""
import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage

from app.core.errors import (InvalidLLMOutputError, LLMNotConfiguredError, LLMProviderError, LLMTimeoutError)
from app.schemas.intent import Intent, IntentResult
from app.services.llm_service import LangChainLLM, UnconfiguredLLM, build_llm_service
from tests.conftest import make_settings
from tests.fakes.fake_llm import make_intent

MSGS = [HumanMessage(content="hi")]


class StubModel:
    """Duck-typed chat model: `script` items are returned/raised in order for structured calls."""

    def __init__(self, script=None, text="ok", chunks=None, delay=0.0, raises=None):
        self.script, self.text, self.chunks, self.delay, self.raises = list(script or []), text, chunks, delay, raises
        self.structured_calls = 0

    def with_structured_output(self, schema, **kwargs):
        self.kwargs = kwargs
        outer = self

        class Runnable:
            async def ainvoke(self, messages):
                outer.structured_calls += 1
                await asyncio.sleep(outer.delay)
                item = outer.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
        return Runnable()

    async def ainvoke(self, messages):
        await asyncio.sleep(self.delay)
        if self.raises:
            raise self.raises
        return SimpleNamespace(content=self.text)

    async def astream(self, messages):
        if self.raises:
            raise self.raises
        for c in self.chunks or []:
            await asyncio.sleep(self.delay)
            yield SimpleNamespace(content=c)


async def test_structured_returns_validated_model_and_passes_method():
    stub = StubModel([make_intent([Intent.GENERAL], "r")])
    result = await LangChainLLM(stub, 5, structured_method="function_calling").structured(IntentResult, MSGS)
    assert result.primary_intent is Intent.GENERAL and stub.kwargs == {"method": "function_calling"}


async def test_structured_accepts_dict_output_and_validates_it():
    good = make_intent([Intent.FINANCE], "r").model_dump(mode="json")
    assert (await LangChainLLM(StubModel([good]), 5).structured(IntentResult, MSGS)).primary_intent is Intent.FINANCE


async def test_malformed_output_is_retried_once_then_succeeds():
    stub = StubModel([OutputParserException("bad json"), make_intent([Intent.GENERAL], "r")])
    assert (await LangChainLLM(stub, 5).structured(IntentResult, MSGS)).primary_intent is Intent.GENERAL
    assert stub.structured_calls == 2


@pytest.mark.parametrize("bad", [{"primary_intent": "NOPE"}, None, OutputParserException("x")])
async def test_persistently_invalid_output_raises_invalid_llm_output(bad):
    stub = StubModel([bad, bad, bad])
    with pytest.raises(InvalidLLMOutputError):
        await LangChainLLM(stub, 5).structured(IntentResult, MSGS)
    assert stub.structured_calls == 3  # initial try + two retries


async def test_timeout_and_provider_errors_are_mapped():
    with pytest.raises(LLMTimeoutError):
        await LangChainLLM(StubModel([make_intent([Intent.GENERAL], "r")], delay=0.5), 0.05).structured(IntentResult, MSGS)
    with pytest.raises(LLMProviderError):
        await LangChainLLM(StubModel([RuntimeError("connection reset sk-secret")]), 5).structured(IntentResult, MSGS)
    with pytest.raises(LLMProviderError) as exc:
        await LangChainLLM(StubModel(raises=RuntimeError("boom sk-secret-key-123456")), 5).complete(MSGS)
    assert "sk-secret" not in exc.value.message  # provider text never reaches the client
    with pytest.raises(LLMTimeoutError):
        await LangChainLLM(StubModel(delay=0.5), 0.05).complete(MSGS)


async def test_complete_and_stream_handle_block_content_and_empty_output():
    assert await LangChainLLM(StubModel(text=" hello "), 5).complete(MSGS) == "hello"
    with pytest.raises(InvalidLLMOutputError):
        await LangChainLLM(StubModel(text="   "), 5).complete(MSGS)
    llm = LangChainLLM(StubModel(chunks=["a", [{"type": "text", "text": "b"}], ""]), 5)
    assert [c async for c in llm.stream(MSGS)] == ["a", "b"]
    with pytest.raises(InvalidLLMOutputError):
        _ = [c async for c in LangChainLLM(StubModel(chunks=[]), 5).stream(MSGS)]


async def test_stream_timeout_is_per_chunk_not_total():
    ok = LangChainLLM(StubModel(chunks=list("abcde"), delay=0.03), 0.1)  # total 0.15s > timeout, each chunk fast
    assert "".join([c async for c in ok.stream(MSGS)]) == "abcde"
    slow = LangChainLLM(StubModel(chunks=["a"], delay=0.5), 0.05)
    with pytest.raises(LLMTimeoutError):
        _ = [c async for c in slow.stream(MSGS)]


async def test_unconfigured_provider_raises_clear_error_and_factory_selects_it():
    llm = build_llm_service(make_settings())  # no API key
    assert isinstance(llm, UnconfiguredLLM)
    with pytest.raises(LLMNotConfiguredError):
        await llm.structured(IntentResult, MSGS)
    with pytest.raises(LLMNotConfiguredError):
        await llm.complete(MSGS)
    with pytest.raises(LLMNotConfiguredError):
        _ = [c async for c in llm.stream(MSGS)]


def test_factory_builds_real_provider_wrappers_when_keys_present():
    openai = build_llm_service(make_settings(llm_provider="openai", openai_api_key="sk-test-placeholder-not-real"))
    gemini = build_llm_service(make_settings(llm_provider="gemini", google_api_key="placeholder-not-real"))
    assert isinstance(openai, LangChainLLM) and isinstance(gemini, LangChainLLM)
    assert "sk-test" not in repr(make_settings(openai_api_key="sk-test-placeholder-not-real"))  # SecretStr masks keys


def test_a_local_port_exhaustion_is_named_as_such_not_blamed_on_the_provider(caplog):
    import logging
    from app.services.llm_service import _map_provider_error, local_connection_problem

    class OpenAIConnectionError(Exception):
        pass
    root = OSError(10048, "Only one usage of each socket address")
    root.winerror = 10048
    wrapped = OpenAIConnectionError("Connection error.")
    wrapped.__cause__ = RuntimeError("httpx.ConnectError")
    wrapped.__cause__.__cause__ = root  # the real chain: OpenAI error > httpx error > OS error
    assert "run out of local ports" in local_connection_problem(wrapped)
    assert local_connection_problem(OpenAIConnectionError("plain network error")) is None  # an ordinary failure gets no misleading hint
    assert local_connection_problem(OSError(111, "refused")) is None
    with caplog.at_level(logging.ERROR, logger="lifeos.llm"):
        error = _map_provider_error(wrapped)
    assert error.code == "llm_provider_error" or error.status_code == 502
    assert "OpenAIConnectionError" in caplog.text and "not an OpenAI outage" in caplog.text and "Only one usage" not in caplog.text  # type + hint only, no raw message

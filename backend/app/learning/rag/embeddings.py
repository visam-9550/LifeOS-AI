"""Embedding providers behind one protocol, with a recorded model version so vectors can be re-indexed when the model changes.

`HashEmbedder` is a deterministic, offline, lexical embedding (hashed word and bigram counts). It has NO semantic understanding: it is
for development and tests only, and the app says so in its model version ("hash-v1").
"""
import hashlib
import logging
import math
import re
from typing import Protocol

from app.core.config import Settings
from app.core.errors import LLMNotConfiguredError

logger = logging.getLogger("lifeos.rag")
_TOKEN = re.compile(r"[a-z0-9_]+")
STOPWORDS = frozenset("a an the of to in on for and or is are was were be been it this that with as at by from how what why when which do does i you my me can".split())


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


class EmbeddingProvider(Protocol):
    model_version: str
    dimensions: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    model_version = "hash-v1"
    dimensions = 384

    def _vector(self, text: str) -> list[float]:
        words = tokens(text)
        grams = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
        vec = [0.0] * self.dimensions
        for g in grams:
            h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
            vec[h % self.dimensions] += 1.0 if (h >> 63) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class OpenAIEmbedder:
    dimensions = 1536

    def __init__(self, settings: Settings) -> None:
        from langchain_openai import OpenAIEmbeddings
        self.model_version = f"openai:{settings.embedding_model}"
        self._client = OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = await self._client.aembed_documents(texts)
        if vectors:
            self.dimensions = len(vectors[0])
        return vectors


class UnconfiguredEmbedder:
    model_version = "unconfigured"
    dimensions = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise LLMNotConfiguredError()


def build_embedder(settings: Settings) -> EmbeddingProvider:
    provider = settings.embedding_provider.lower()
    has_key = settings.openai_api_key is not None
    if provider == "hash" or (provider == "auto" and not has_key):
        if provider == "auto":
            logger.warning("No OpenAI key: documents use the offline hash embedder (lexical only, no semantic search).")
        return HashEmbedder()
    if not has_key:
        return UnconfiguredEmbedder()
    return OpenAIEmbedder(settings)

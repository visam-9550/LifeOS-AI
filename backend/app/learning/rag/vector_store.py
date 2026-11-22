"""Qdrant vector store. Vectors and routing metadata only: the text and all records live in MongoDB (the source of truth).

OWNERSHIP IS ENFORCED HERE: every search and delete carries a `user_id` condition that this class adds itself. No filter built
from model output or request data can widen it, because callers pass identifiers, never filters.
"""
import re
import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qm

from app.core.config import Settings

_NS = uuid.UUID("5f0a8b1e-6c1d-4b8e-9d57-2a7c0c9f1e11")


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    document_id: str
    score: float


def collection_name(prefix: str, model_version: str, dimensions: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", model_version.lower()).strip("_")
    return f"{prefix}_{slug}_{dimensions}"


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_NS, chunk_id))


class QdrantStore:
    def __init__(self, settings: Settings) -> None:
        if settings.qdrant_url:
            self._client = AsyncQdrantClient(url=settings.qdrant_url, timeout=15)
            self._remote = True
        elif settings.qdrant_path == ":memory:":
            self._client = AsyncQdrantClient(location=":memory:")
            self._remote = False
        else:
            self._client = AsyncQdrantClient(path=settings.qdrant_path)
            self._remote = False

    async def ensure(self, collection: str, dimensions: int) -> None:
        if await self._client.collection_exists(collection):
            return
        await self._client.create_collection(collection, vectors_config=qm.VectorParams(size=dimensions, distance=qm.Distance.COSINE))
        if self._remote:
            for field in ("user_id", "document_id"):
                await self._client.create_payload_index(collection, field, field_schema=qm.PayloadSchemaType.KEYWORD)

    async def upsert(self, collection: str, items: list[tuple[str, list[float], dict[str, Any]]]) -> None:
        """items: (chunk_id, vector, payload). The payload must include user_id and document_id."""
        points = [qm.PointStruct(id=point_id(cid), vector=vec, payload={**payload, "chunk_id": cid}) for cid, vec, payload in items]
        await self._client.upsert(collection, points=points, wait=True)

    @staticmethod
    def _owner_filter(user_id: str, document_ids: list[str] | None = None) -> qm.Filter:
        must: list[Any] = [qm.FieldCondition(key="user_id", match=qm.MatchValue(value=user_id))]
        if document_ids is not None:
            must.append(qm.FieldCondition(key="document_id", match=qm.MatchAny(any=document_ids)))
        return qm.Filter(must=must)

    async def search(self, collection: str, vector: list[float], *, user_id: str, limit: int,
                     document_ids: list[str] | None = None) -> list[VectorHit]:
        if not await self._client.collection_exists(collection):
            return []
        res = await self._client.query_points(collection, query=vector, query_filter=self._owner_filter(user_id, document_ids),
                                              limit=limit, with_payload=True)
        return [VectorHit(chunk_id=p.payload["chunk_id"], document_id=p.payload["document_id"], score=float(p.score)) for p in res.points
                if p.payload and p.payload.get("user_id") == user_id]  # belt and braces: re-check ownership on the way out

    async def delete_document(self, collection: str, *, user_id: str, document_id: str) -> None:
        if await self._client.collection_exists(collection):
            await self._client.delete(collection, points_selector=qm.FilterSelector(filter=self._owner_filter(user_id, [document_id])), wait=True)

    async def count(self, collection: str, *, user_id: str, document_id: str | None = None) -> int:
        if not await self._client.collection_exists(collection):
            return 0
        res = await self._client.count(collection, count_filter=self._owner_filter(user_id, [document_id] if document_id else None), exact=True)
        return res.count

    async def close(self) -> None:
        await self._client.close()

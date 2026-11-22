"""Retrieval: query transformation > vector search (ownership-filtered) > lexical rerank > context validation.

Chunk TEXT is always read from MongoDB, scoped to the user again; Qdrant only says which chunks are close. Chunks that look like
they contain instructions aimed at the model are excluded from the context and counted, never silently passed through.
"""
from dataclasses import dataclass
from typing import Any

from bson import ObjectId

from app.core.config import Settings
from app.learning.rag.citations import RetrievedChunk
from app.learning.rag.embeddings import EmbeddingProvider, tokens
from app.learning.rag.vector_store import QdrantStore
from app.learning.safety import looks_like_injection
from app.repositories.owned import OwnedRepository

VECTOR_WEIGHT, LEXICAL_WEIGHT = 0.7, 0.3
CANDIDATES = 4  # fetch this many times k from the vector index, then rerank down to k


@dataclass
class Retrieval:
    hits: list[RetrievedChunk]
    excluded_suspicious: int
    considered: int  # chunks that came back from the index before filtering
    indexed_documents: int
    stale_documents: int  # indexed with a different embedding model: they need a re-index before they can be searched
    query_used: str


def transform_query(query: str) -> str:
    """Normalise whitespace and cap length. (Deliberately no LLM rewrite: a rewrite is another place for injected text to act.)"""
    return " ".join(query.split())[:500]


def lexical_score(query_tokens: set[str], text: str) -> float:
    if not query_tokens:
        return 0.0
    return len(query_tokens & set(tokens(text))) / len(query_tokens)


class Retriever:
    def __init__(self, settings: Settings, embedder: EmbeddingProvider, store: QdrantStore, docs: OwnedRepository, chunks: OwnedRepository) -> None:
        self._s = settings
        self._embedder = embedder
        self._store = store
        self._docs = docs
        self._chunks = chunks

    async def retrieve(self, user_id: ObjectId, query: str, *, document_ids: list[ObjectId] | None = None, k: int | None = None) -> Retrieval:
        k = k or self._s.rag_top_k
        q = transform_query(query)
        scope: dict[str, Any] = {"status": "indexed"}
        if document_ids is not None:
            scope["_id"] = {"$in": document_ids}  # ownership still applies: the repository adds user_id
        docs = await self._docs.list(user_id, scope, limit=200)
        current = [d for d in docs if d.get("embedding_model") == self._embedder.model_version]
        stale = len(docs) - len(current)
        empty = Retrieval([], 0, 0, len(docs), stale, q)
        if not current or not q:
            return empty
        [vector] = await self._embedder.embed([q])
        by_collection: dict[str, list[str]] = {}
        for d in current:
            by_collection.setdefault(d["collection"], []).append(str(d["_id"]))
        vector_hits = []
        for collection, ids in by_collection.items():
            vector_hits += await self._store.search(collection, vector, user_id=str(user_id), limit=k * CANDIDATES, document_ids=ids)
        if not vector_hits:
            return empty
        wanted = [ObjectId(h.chunk_id) for h in vector_hits]
        rows = {str(c["_id"]): c for c in await self._chunks.list(user_id, {"_id": {"$in": wanted}}, limit=len(wanted))}
        titles = {str(d["_id"]): d["title"] for d in current}
        qt = set(tokens(q))
        scored, excluded = [], 0
        for h in vector_hits:
            row = rows.get(h.chunk_id)
            if row is None or str(row["document_id"]) not in titles:
                continue  # a vector without a record the user owns is ignored
            if row.get("suspicious") or looks_like_injection(row["text"]):
                excluded += 1
                continue
            lex = lexical_score(qt, row["text"])
            combined = VECTOR_WEIGHT * max(0.0, h.score) + LEXICAL_WEIGHT * lex
            if combined >= self._s.rag_min_score:
                scored.append((combined, h, row, lex))
        scored.sort(key=lambda x: x[0], reverse=True)
        hits = [RetrievedChunk(n=i, chunk_id=h.chunk_id, document_id=h.document_id, title=titles[h.document_id], section=row.get("section"),
                               text=row["text"], score=round(c, 4), vector_score=round(h.score, 4), lexical_score=round(lex, 4))
                for i, (c, h, row, lex) in enumerate(scored[:k], start=1)]
        return Retrieval(hits, excluded, len(vector_hits), len(docs), stale, q)

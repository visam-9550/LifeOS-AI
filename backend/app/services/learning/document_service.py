"""Learning documents: validation > extraction > cleaning > chunking > embedding > Qdrant, plus re-index and deletion.

MongoDB holds the document and chunk records (source of truth). Qdrant holds vectors keyed by chunk id. The raw cleaned text is
kept in private file storage so a document can be re-chunked and re-embedded when the model or the chunking settings change.
"""
import hashlib
import re
from pathlib import PurePath
from typing import Any

from bson import ObjectId

from app.core.config import Settings
from app.core.errors import DocumentError, LearningConflictError, RecordNotFoundError
from app.learning.rag.chunking import chunk_text, clean_text
from app.learning.rag.embeddings import EmbeddingProvider
from app.learning.rag.vector_store import QdrantStore, collection_name
from app.learning.safety import looks_like_injection
from app.repositories.owned import OwnedRepository
from app.schemas import learning_rag as g
from app.services.refs import is_object_id
from app.storage import FileStoreError, LocalFileStore

TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".rst", ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c", ".h", ".cpp", ".cs",
                   ".rb", ".php", ".sql", ".sh", ".json", ".yaml", ".yml", ".toml", ".ini", ".html", ".css", ".csv", ".log", ".ipynb_text"}
BATCH = 64


def safe_filename(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name
    return re.sub(r"[^A-Za-z0-9._ -]", "_", base)[:100].strip() or "document.txt"


def decode_text(data: bytes) -> str:
    if b"\x00" in data:
        raise DocumentError("That looks like a binary file, not text.")
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(encoding)
            if encoding == "utf-16" and not data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return text
        except UnicodeDecodeError:
            continue
    raise DocumentError("That file is not valid UTF-8 text. Save it as UTF-8 and try again.")


class DocumentService:
    def __init__(self, settings: Settings, docs: OwnedRepository, chunks: OwnedRepository, files: LocalFileStore, embedder: EmbeddingProvider,
                 store: QdrantStore) -> None:
        self._s = settings
        self._docs = docs
        self._chunks = chunks
        self._files = files
        self._embedder = embedder
        self._store = store

    # ------------------------------------------------------------------ upload
    async def upload(self, user_id: ObjectId, filename: str, data: bytes, title: str | None = None) -> dict[str, Any]:
        name = safe_filename(filename)
        ext = PurePath(name).suffix.lower()
        if ext == ".pdf":
            raise DocumentError("PDF is not supported yet. Export it as .txt or .md and upload that.")
        if ext not in TEXT_EXTENSIONS:
            raise DocumentError("Unsupported file type. Upload plain text, Markdown, or source code.")
        if not data:
            raise DocumentError("That file is empty.")
        if len(data) > self._s.rag_max_upload_bytes:
            raise DocumentError(f"That file is over {self._s.rag_max_upload_bytes // (1024 * 1024)} MB.")
        if await self._docs.count(user_id) >= self._s.rag_max_documents_per_user:
            raise DocumentError(f"You can keep up to {self._s.rag_max_documents_per_user} documents. Delete one first.")
        text = clean_text(decode_text(data))
        if len(text) < 20:
            raise DocumentError("There is not enough readable text in that file.")
        key = await self._files.save(str(user_id), text.encode("utf-8"))
        doc = await self._docs.insert(user_id, {
            "title": " ".join((title or name).split())[:120], "filename": name, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "storage_key": key, "status": "processing", "chunk_count": 0, "suspicious_chunks": 0, "embedding_model": None, "collection": None,
            "chunking": {}, "error": None})
        if doc is None:
            await self._files.delete(key)
            raise LearningConflictError("You already uploaded this document.")
        return await self._index(user_id, doc, text)

    # ------------------------------------------------------------------ indexing (also used by re-index)
    async def _index(self, user_id: ObjectId, doc: dict[str, Any], text: str) -> dict[str, Any]:
        chunks = chunk_text(text, size=self._s.rag_chunk_chars, overlap=self._s.rag_chunk_overlap)
        if not chunks:
            await self._docs.set(user_id, doc["_id"], {"status": "failed", "error": "No text could be extracted."})
            return await self._docs.get(user_id, doc["_id"]) or doc
        collection = collection_name(self._s.qdrant_collection_prefix, self._embedder.model_version, self._embedder.dimensions)
        stored: list[dict[str, Any]] = []
        try:
            for c in chunks:
                row = await self._chunks.insert(user_id, {
                    "document_id": doc["_id"], "position": c.position, "section": c.section, "text": c.text, "char_start": c.char_start,
                    "char_end": c.char_end, "sha256": hashlib.sha256(c.text.encode()).hexdigest(), "suspicious": looks_like_injection(c.text)})
                assert row is not None
                stored.append(row)
            vectors: list[list[float]] = []
            for i in range(0, len(stored), BATCH):
                vectors += await self._embedder.embed([r["text"] for r in stored[i:i + BATCH]])
            await self._store.ensure(collection, len(vectors[0]))
            await self._store.upsert(collection, [(str(r["_id"]), v, {"user_id": str(user_id), "document_id": str(doc["_id"]),
                                                                   "position": r["position"], "model": self._embedder.model_version})
                                                  for r, v in zip(stored, vectors, strict=True)])
        except Exception as exc:  # noqa: BLE001  (any failure leaves a clean, retryable 'failed' document)
            await self._store.delete_document(collection, user_id=str(user_id), document_id=str(doc["_id"]))
            await self._chunks.delete_where(user_id, {"document_id": doc["_id"]})
            await self._docs.set(user_id, doc["_id"], {"status": "failed", "chunk_count": 0, "error": f"Indexing failed ({type(exc).__name__}). You can retry."})
            return await self._docs.get(user_id, doc["_id"]) or doc
        await self._docs.set(user_id, doc["_id"], {
            "status": "indexed", "chunk_count": len(stored), "suspicious_chunks": sum(1 for r in stored if r["suspicious"]), "error": None,
            "embedding_model": self._embedder.model_version, "collection": collection,
            "chunking": {"size": self._s.rag_chunk_chars, "overlap": self._s.rag_chunk_overlap}})
        return await self._docs.get(user_id, doc["_id"]) or doc

    # ------------------------------------------------------------------ read / delete / reindex
    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._docs.get(user_id, ObjectId(ref.strip())) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    async def list_all(self, user_id: ObjectId) -> list[dict[str, Any]]:
        return await self._docs.list(user_id, limit=200)

    async def delete(self, user_id: ObjectId, ref: str) -> None:
        doc = await self.get(user_id, ref)
        if doc.get("collection"):
            await self._store.delete_document(doc["collection"], user_id=str(user_id), document_id=str(doc["_id"]))  # vectors first: a failure keeps the record
        await self._chunks.delete_where(user_id, {"document_id": doc["_id"]})
        try:
            await self._files.delete(doc["storage_key"])
        except FileStoreError:
            pass
        await self._docs.delete(user_id, doc["_id"])

    async def reindex(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self.get(user_id, ref)
        if doc["status"] == "processing":
            raise LearningConflictError("That document is already being indexed.")
        claimed = await self._docs.set(user_id, doc["_id"], {"status": "processing", "error": None}, expect={"status": doc["status"]})
        if not claimed:
            raise LearningConflictError("That document is already being indexed.")
        if doc.get("collection"):
            await self._store.delete_document(doc["collection"], user_id=str(user_id), document_id=str(doc["_id"]))
        await self._chunks.delete_where(user_id, {"document_id": doc["_id"]})
        try:
            text = (await self._files.read(doc["storage_key"])).decode("utf-8")
        except FileStoreError:
            await self._docs.set(user_id, doc["_id"], {"status": "failed", "error": "The stored text is missing: upload the document again."})
            return await self._docs.get(user_id, doc["_id"]) or doc
        return await self._index(user_id, doc, text)

    def view(self, d: dict[str, Any]) -> g.DocumentOut:
        stale = d["status"] == "indexed" and d.get("embedding_model") != self._embedder.model_version
        return g.DocumentOut(id=str(d["_id"]), title=d["title"], filename=d["filename"], size_bytes=d["size_bytes"], status=d["status"],
                             chunk_count=d.get("chunk_count", 0), suspicious_chunks=d.get("suspicious_chunks", 0),
                             embedding_model=d.get("embedding_model"), chunking=d.get("chunking", {}), needs_reindex=stale, error=d.get("error"),
                             created_at=d["created_at"], updated_at=d["updated_at"])

"""Long-term memory policy.

* Only content the user explicitly asked to remember is stored (the permission layer requires an explicit request).
* Sensitive data (credentials, cards, national ids) is refused; the refusal never repeats the content.
* Identical memories are not duplicated; a different statement about the same topic is reported as a conflict instead of
  silently overwriting or silently keeping both.
* Every memory records provenance (where/when it came from); deleted memories are soft-deleted and purged after 30 days.
"""
import re
from datetime import timedelta
from typing import Any

from bson import ObjectId

from app.core.errors import MemoryConflictError, SensitiveDataError, ToolValidationError
from app.models.memory import Memory
from app.repositories.memory_repository import MemoryRepository
from app.schemas.memory import MemoryPatch, MemorySaveIn
from app.services.refs import choose_one, is_object_id
from app.utils.sensitive import sensitive_reason
from app.utils.time import utcnow

MAX_MEMORIES_PER_USER = 200
PURGE_AFTER = timedelta(days=30)
_STOPWORDS = {"the", "and", "for", "that", "this", "with", "what", "when", "how", "are", "you", "your", "about", "any",
              "from", "have", "has", "was", "can", "does", "did", "who", "which", "tell", "know", "remember", "please", "its"}


def content_key(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOPWORDS}


class MemoryService:
    def __init__(self, memories: MemoryRepository) -> None:
        self._memories = memories

    async def save(self, user_id: ObjectId, data: MemorySaveIn, *, source: dict[str, Any]) -> tuple[Memory, bool]:
        """(memory, already_saved). Raises SensitiveDataError / MemoryConflictError / ToolValidationError."""
        self.reject_sensitive(data.content)
        key = content_key(data.content)
        active = await self._memories.active(user_id)
        for existing in active:
            if existing.content_key == key:
                return existing, True
        if data.topic:
            clash = next((m for m in active if m.topic == data.topic), None)
            if clash:
                raise MemoryConflictError(
                    f"Not saved: you already have a memory about '{data.topic}' (\"{clash.content[:120]}\"). "
                    "Ask me to update it if you want to replace it.")
        if len(active) >= MAX_MEMORIES_PER_USER:
            raise ToolValidationError(f"You have reached the limit of {MAX_MEMORIES_PER_USER} saved memories. Delete some first.")
        created = await self._memories.create(user_id, {
            "content": data.content, "content_key": key, "category": data.category, "topic": data.topic,
            "source": source, "confidence": 1.0})
        return created, False

    async def update(self, user_id: ObjectId, ref: str, patch: MemoryPatch) -> Memory:
        return await self.update_by_id(user_id, (await self._resolve(user_id, ref)).id, patch)

    async def update_by_id(self, user_id: ObjectId, memory_id: ObjectId, patch: MemoryPatch) -> Memory:
        current = await self._memories.get(user_id, memory_id)
        if current is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("I couldn't find that memory.")
        changes: dict[str, Any] = {}
        if patch.content is not None:
            content = " ".join(patch.content.split())
            self.reject_sensitive(content)
            changes.update(content=content, content_key=content_key(content))
        if patch.category is not None:
            changes["category"] = patch.category
        if patch.topic is not None:
            changes["topic"] = patch.topic
            clash = next((m for m in await self._memories.active(user_id) if m.topic == patch.topic and m.id != current.id), None)
            if clash:
                raise MemoryConflictError(f"Another memory already covers '{patch.topic}'.")
        updated = await self._memories.update(user_id, memory_id, changes, current)
        assert updated is not None
        return updated

    async def delete(self, user_id: ObjectId, ref: str) -> Memory:
        memory = await self._resolve(user_id, ref)
        await self._memories.soft_delete(user_id, memory.id, utcnow() + PURGE_AFTER)
        return memory

    async def delete_by_id(self, user_id: ObjectId, memory_id: ObjectId) -> bool:
        return await self._memories.soft_delete(user_id, memory_id, utcnow() + PURGE_AFTER)

    async def get(self, user_id: ObjectId, memory_id: ObjectId) -> Memory | None:
        return await self._memories.get(user_id, memory_id)

    async def search(self, user_id: ObjectId, *, query: str | None, category: str | None, limit: int) -> tuple[list[Memory], int]:
        items = await self._memories.active(user_id, category=category)
        if query:
            needle = query.lower().strip()
            items = [m for m in items if needle in m.content.lower() or needle in (m.topic or "")]
        return items[:limit], len(items)

    async def retrieve(self, user_id: ObjectId, query: str, limit: int) -> list[Memory]:
        """Memories ranked by word overlap with `query` (content and topic). Nothing is returned when nothing is relevant."""
        wanted = _tokens(query)
        scored = []
        for m in await self._memories.active(user_id):
            score = len(wanted & _tokens(m.content)) + 1.5 * len(wanted & _tokens(m.topic or ""))
            if score > 0:
                scored.append((score, m.created_at, m))
        scored.sort(key=lambda row: (-row[0], -row[1].timestamp()))
        return [m for _, _, m in scored[:limit]]

    async def _resolve(self, user_id: ObjectId, ref: str) -> Memory:
        if is_object_id(ref):
            found = await self._memories.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found else [], ref, "memory", lambda m: m.content)
        return choose_one(await self._memories.find_by_text(user_id, ref), ref, "memory", lambda m: m.content)

    @staticmethod
    def reject_sensitive(text: str) -> None:
        reason = sensitive_reason(text)
        if reason:
            raise SensitiveDataError(f"I won't store that: it looks like a {reason}. Keep it in a password manager instead.")

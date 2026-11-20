"""Direct access to the user's saved memories (view, add, edit, delete). Same rules as the memory agent."""
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import NotFoundError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import memory as m
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/memories", tags=["memories"])


class MemoryNotFound(NotFoundError):
    code, message = "memory_not_found", "Memory not found."


@router.post("", response_model=m.MemorySavedOut, status_code=201)
async def save_memory(payload: m.MemorySaveIn, response: Response, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> m.MemorySavedOut:
    memory, already = await container.memory_service.save(user.id, payload, source={"type": "api", "consent": "user_action"})
    if already:
        response.status_code = 200
    return m.MemorySavedOut(item=m.MemoryItem.from_model(memory), already_saved=already)


@router.get("", response_model=m.MemoryListOut)
async def list_memories(q: str | None = Query(None, max_length=200), category: m.Category | None = None,
                        limit: int = Query(20, ge=1, le=50), user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> m.MemoryListOut:
    items, total = await container.memory_service.search(user.id, query=q, category=category, limit=limit)
    return m.MemoryListOut(items=[m.MemoryItem.from_model(x) for x in items], total=total)


@router.patch("/{memory_id}", response_model=m.MemoryItem)
async def update_memory(memory_id: str, payload: m.MemoryPatch, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> m.MemoryItem:
    oid = parse_object_id(memory_id)
    if not await container.memory_service.get(user.id, oid):
        raise MemoryNotFound()
    return m.MemoryItem.from_model(await container.memory_service.update_by_id(user.id, oid, payload))


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: str, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> Response:
    if not await container.memory_service.delete_by_id(user.id, parse_object_id(memory_id)):
        raise MemoryNotFound()
    return Response(status_code=204)

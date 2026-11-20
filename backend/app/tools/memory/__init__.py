"""Memory tools. Provenance (conversation + execution) is attached here from the authenticated tool context."""
from app.schemas import memory as m
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.memory_service import MemoryService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _lines(items: list[m.MemoryItem]) -> str:
    return "\n".join(f"  - {i.content}" + (f" [{i.category}]" if i.category != "other" else "") for i in items)


def register(registry: ToolRegistry, svc: MemoryService) -> None:
    M = Intent.MEMORY

    async def save(ctx: ToolContext, i: m.MemorySaveIn) -> m.MemorySavedOut:
        memory, already = await svc.save(ctx.user_id, i, source={
            "type": "agent", "conversation_id": str(ctx.conversation_id), "execution_id": str(ctx.execution_id),
            "consent": "explicit_request"})
        return m.MemorySavedOut(item=m.MemoryItem.from_model(memory), already_saved=already)

    async def update(ctx: ToolContext, i: m.MemoryUpdateIn) -> m.MemorySavedOut:
        patch = m.MemoryPatch(**i.model_dump(exclude={"memory"}))
        return m.MemorySavedOut(item=m.MemoryItem.from_model(await svc.update(ctx.user_id, i.memory, patch)))

    async def delete(ctx: ToolContext, i: m.MemoryRefIn) -> m.MemoryDeletedOut:
        memory = await svc.delete(ctx.user_id, i.memory)
        return m.MemoryDeletedOut(id=str(memory.id), content=memory.content)

    async def retrieve(ctx: ToolContext, i: m.MemoryRetrieveIn) -> m.MemoryListOut:
        found = await svc.retrieve(ctx.user_id, i.query, i.limit)
        return m.MemoryListOut(items=[m.MemoryItem.from_model(x) for x in found], total=len(found))

    async def search(ctx: ToolContext, i: m.MemorySearchIn) -> m.MemoryListOut:
        found, total = await svc.search(ctx.user_id, query=i.query, category=i.category, limit=i.limit)
        return m.MemoryListOut(items=[m.MemoryItem.from_model(x) for x in found], total=total)

    specs = [
        ToolSpec("memory_save", "SAVE_MEMORY", M, "Remember a fact or preference the user explicitly asks to save", m.MemorySaveIn,
                 m.MemorySavedOut, save, Cat.INTERNAL_WRITE,
                 render=lambda o: ("I already had that saved: " if o.already_saved else "Saved: ") + f"\"{o.item.content}\"",
                 describe=lambda i: f"Remember: \"{i.content}\"", screen=lambda i: svc.reject_sensitive(i.content)),
        ToolSpec("memory_update", "UPDATE_MEMORY", M, "Change a saved memory", m.MemoryUpdateIn, m.MemorySavedOut, update,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Updated: \"{o.item.content}\"",
                 describe=lambda i: f"Update the memory matching '{i.memory}'",
                 screen=lambda i: svc.reject_sensitive(i.content) if i.content else None),
        ToolSpec("memory_delete", "DELETE_MEMORY", M, "Forget a saved memory the user asks to remove", m.MemoryRefIn,
                 m.MemoryDeletedOut, delete, Cat.INTERNAL_WRITE, render=lambda o: f"Forgot: \"{o.content}\"",
                 describe=lambda i: f"Forget the memory matching '{i.memory}'"),
        ToolSpec("memory_retrieve", "RETRIEVE_MEMORY", M, "Find saved memories relevant to a topic or question", m.MemoryRetrieveIn,
                 m.MemoryListOut, retrieve, Cat.READ, idempotency="read_only",
                 render=lambda o: "I don't have anything saved that is relevant." if not o.items else "Relevant things I remember:\n" + _lines(o.items)),
        ToolSpec("memory_search", "SEARCH_MEMORIES", M, "List or search saved memories", m.MemorySearchIn, m.MemoryListOut, search,
                 Cat.READ, idempotency="read_only",
                 render=lambda o: "You have no matching memories." if not o.items else f"{o.total} saved memory(ies):\n" + _lines(o.items)),
    ]
    for spec in specs:
        registry.register(spec)

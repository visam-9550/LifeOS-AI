"""Shopping tools: the shopping list (always available) and product search/comparison (only when web search is configured). Nothing is ever bought."""
from app.schemas import research as r
from app.schemas import shopping as sh
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.research_service import ResearchService, local_today
from app.services.shopping_service import ShoppingService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec
from app.tools.research import report_text


def _line(i: sh.ItemOut) -> str:
    qty = f"{i.quantity} × " if i.quantity > 1 else ""
    extra = "; ".join(x for x in (i.notes, i.price) if x)
    return f"  - {qty}{i.name}" + (f" ({extra})" if extra else "")


def products_text(o: sh.ProductSearchOut) -> str:
    if not o.products:
        return f"I couldn't find specific products for “{o.query}” in the sources." + ("\n" + "\n".join(o.notes) if o.notes else "")
    lines = [f"Options for “{o.query}” (from live web sources):"]
    for n, p in enumerate(o.products, 1):
        price = p.price or "price not shown"
        lines.append(f"{n}. {p.name} — {price}" + (f": {p.why}" if p.why else ""))
        if p.url:
            lines.append(f"   {p.url}")
    if o.notes:
        lines += [""] + [f"• {n}" for n in o.notes]
    lines += ["", "Say “add the first one to my shopping list” to save one. I never buy anything for you."]
    return "\n".join(lines)


def register(registry: ToolRegistry, svc: ShoppingService, research: ResearchService | None) -> None:
    S = Intent.SHOPPING

    async def add(ctx: ToolContext, i: sh.ItemsIn) -> sh.AddedOut:
        return await svc.add(ctx.user_id, i.items, i.notes)

    async def list_items(ctx: ToolContext, i: sh.ListIn) -> sh.ItemListOut:
        return await svc.items(ctx.user_id, i.status)

    async def bought(ctx: ToolContext, i: sh.ItemRefIn) -> sh.ItemOut:
        return await svc.mark(ctx.user_id, i.item, True)

    async def remove(ctx: ToolContext, i: sh.ItemRefIn) -> sh.RemovedOut:
        return await svc.remove(ctx.user_id, i.item)

    def added_text(o: sh.AddedOut) -> str:
        parts = []
        if o.added:
            parts.append("Added to your shopping list:\n" + "\n".join(_line(x) for x in o.added))
        if o.already:
            parts.append("Already on the list: " + ", ".join(o.already) + ".")
        return "\n".join(parts) or "Nothing was added."

    def list_text(o: sh.ItemListOut) -> str:
        if not o.items:
            return "Your shopping list is empty."
        return f"Your shopping list ({o.open} to buy):\n" + "\n".join(_line(x) + (" ✓ bought" if x.status == "bought" else "") for x in o.items)

    specs = [
        ToolSpec("shopping_add", "ADD_TO_SHOPPING_LIST", S, "Add one or more things to the user's shopping list", sh.ItemsIn, sh.AddedOut, add,
                 Cat.INTERNAL_WRITE, render=added_text, describe=lambda i: f"Add {', '.join(i.items)} to your shopping list"),
        ToolSpec("shopping_list", "GET_SHOPPING_LIST", S, "Show the shopping list", sh.ListIn, sh.ItemListOut, list_items, Cat.READ,
                 idempotency="read_only", render=list_text),
        ToolSpec("shopping_bought", "MARK_BOUGHT", S, "Tick an item off the shopping list as bought", sh.ItemRefIn, sh.ItemOut, bought,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Ticked off '{o.name}'.", describe=lambda i: f"Mark '{i.item}' as bought"),
        ToolSpec("shopping_remove", "REMOVE_FROM_SHOPPING_LIST", S, "Remove an item from the shopping list", sh.ItemRefIn, sh.RemovedOut, remove,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Removed '{o.name}' from your shopping list.", describe=lambda i: f"Remove '{i.item}' from your shopping list"),
    ]
    for spec in specs:
        registry.register(spec)
    if research is not None and research.available:
        register_search(registry, svc, research)


def register_search(registry: ToolRegistry, svc: ShoppingService, research: ResearchService) -> None:
    """Product search and comparison: only when a web search provider is configured."""
    S = Intent.SHOPPING
    specs: list[ToolSpec] = []
    if True:
        async def search(ctx: ToolContext, i: sh.ProductSearchIn) -> sh.ProductSearchOut:
            return await svc.search_products(i, today=local_today(ctx.now, ctx.timezone))

        async def compare(ctx: ToolContext, i: r.CompareIn) -> r.ReportOut:
            return await research.compare(ctx.user_id, i, today=local_today(ctx.now, ctx.timezone), idempotency_key=ctx.idempotency_key)

        specs += [
            ToolSpec("shopping_search", "SEARCH_PRODUCTS", S, "Find products to buy that fit what the user wants (and their budget) from live web "
                     "sources, with prices only when a source states them", sh.ProductSearchIn, sh.ProductSearchOut, search, Cat.READ,
                     idempotency="read_only", timeout_seconds=120.0, render=products_text),
            ToolSpec("shopping_compare", "COMPARE_PRODUCTS", S, "Compare two to six named products side by side from live web sources",
                     r.CompareIn, r.ReportOut, compare, Cat.READ, idempotency="key", timeout_seconds=180.0, max_retries=0, render=report_text,
                     describe=lambda i: f"Compare {', '.join(i.options)}"),
        ]
    for spec in specs:
        registry.register(spec)

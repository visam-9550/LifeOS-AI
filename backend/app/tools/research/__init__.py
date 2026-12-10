"""Research tools. Registered only when a web search provider is configured, so the agent never pretends research happened.

All are category A (read): they gather public information and save a copy to the user's own research history, they never change the user's other
data. Report-producing tools dedupe on the execution's idempotency key, so a retry returns the saved report instead of searching again.
"""
from app.schemas import research as r
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.research_service import ResearchService, local_today
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec

DEPTH_WORD = {"quick": "quick", "standard": "", "deep": "in-depth "}


def report_text(o: r.ReportOut) -> str:
    """The chat reply: the answer with numbered citations, then the sources with their links, then a link to the full report."""
    parts = [o.title, "", o.summary]
    if o.comparison:
        c = o.comparison
        for row in c.rows:
            parts += ["", row["option"]] + [f"• {crit}: {val}" for crit, val in zip(c.criteria, row["cells"])]
        if c.verdict:
            parts += ["", "Which to choose", c.verdict]
    if o.key_points:
        parts += ["", "Key points"] + [f"• {k}" for k in o.key_points]
    for s in o.sections:
        parts += ["", s.heading, s.body]
    if o.caveats:
        parts += ["", "Keep in mind"] + [f"• {c}" for c in o.caveats]
    cited = [s for s in o.sources if s.cited] or o.sources
    if cited:
        parts += ["", "Sources"] + [f"[{s.n}] {s.title} — {s.url}" for s in cited]
    parts += ["", f"Full report: /research/{o.id}"]
    return "\n".join(parts).strip()


def search_text(o: r.WebSearchOut) -> str:
    parts = [f"Web results for “{o.query}”:"]
    if o.findings:
        parts += ["", o.findings]
    parts += [""] + [f"[{h.n}] {h.title} — {h.url}" for h in o.results[:8]]
    return "\n".join(parts) if o.results or o.findings else f"The web search found nothing for “{o.query}”."


def register(registry: ToolRegistry, svc: ResearchService, *, timeout: float = 180.0) -> None:
    R = Intent.RESEARCH

    async def research(ctx: ToolContext, i: r.ResearchIn) -> r.ReportOut:
        return await svc.research(ctx.user_id, i, today=local_today(ctx.now, ctx.timezone), idempotency_key=ctx.idempotency_key)

    async def compare(ctx: ToolContext, i: r.CompareIn) -> r.ReportOut:
        return await svc.compare(ctx.user_id, i, today=local_today(ctx.now, ctx.timezone), idempotency_key=ctx.idempotency_key)

    async def web_search(ctx: ToolContext, i: r.WebSearchIn) -> r.WebSearchOut:
        return await svc.web_search(i)

    async def read_page(ctx: ToolContext, i: r.ReadPageIn) -> r.ReportOut:
        return await svc.read_page(ctx.user_id, i, today=local_today(ctx.now, ctx.timezone), idempotency_key=ctx.idempotency_key)

    async def list_reports(ctx: ToolContext, i: r.ReportListIn) -> r.ReportListOut:
        return await svc.list_reports(ctx.user_id, i.query, i.limit)

    async def get_report(ctx: ToolContext, i: r.ReportRefIn) -> r.ReportOut:
        return await svc.get_report(ctx.user_id, i.report)

    def list_text(o: r.ReportListOut) -> str:
        if not o.items:
            return "You have no saved research yet."
        return "Your saved research:\n" + "\n".join(f"• {x.title} ({x.created_at:%d %b %Y}, {x.sources} sources) — /research/{x.id}" for x in o.items)

    for spec in (
        ToolSpec("research_topic", "RESEARCH_TOPIC", R,
                 "Research a question on the live web and write a report where every claim cites its source (news, facts, numbers, explanations of "
                 "current topics, pros and cons). The report is saved to the user's research history",
                 r.ResearchIn, r.ReportOut, research, Cat.READ, idempotency="key", timeout_seconds=timeout, max_retries=0, render=report_text,
                 describe=lambda i: f"Research ({i.depth}) “{i.question}” on the web"),
        ToolSpec("research_compare", "COMPARE_INFORMATION", R,
                 "Compare two to six named options (products, services, tools, places, plans) side by side from live web sources, with a table and "
                 "citations", r.CompareIn, r.ReportOut, compare, Cat.READ, idempotency="key", timeout_seconds=timeout, max_retries=0, render=report_text,
                 describe=lambda i: f"Compare {', '.join(i.options)} using web sources"),
        ToolSpec("research_web_search", "SEARCH_WEB", R,
                 "Run one quick web search and list the results with links (use when the user just wants links or a quick look-up)",
                 r.WebSearchIn, r.WebSearchOut, web_search, Cat.READ, idempotency="read_only", timeout_seconds=60.0, render=search_text,
                 describe=lambda i: f"Search the web for “{i.query}”"),
        ToolSpec("research_read_page", "OPEN_SOURCE", R,
                 "Read a web page the user linked (http/https) and summarise it, or answer the user's question about it",
                 r.ReadPageIn, r.ReportOut, read_page, Cat.READ, idempotency="key", timeout_seconds=90.0, max_retries=0, render=report_text,
                 describe=lambda i: f"Read and summarise {i.url}"),
        ToolSpec("research_list_reports", "LIST_RESEARCH", R, "List the user's saved research reports", r.ReportListIn, r.ReportListOut,
                 list_reports, Cat.READ, idempotency="read_only", render=list_text),
        ToolSpec("research_get_report", "GET_RESEARCH", R, "Show a saved research report again (by id, or words from its title; 'latest' for the newest)",
                 r.ReportRefIn, r.ReportOut, get_report, Cat.READ, idempotency="read_only", render=report_text),
    ):
        registry.register(spec)

"""Research agent: plan web searches, run them, and write a cited report from what was found. Reports are saved to the user's research history.

Flow for a question:  plan queries (model) -> search them in parallel (provider) -> number the unique sources -> write the report from those sources
only (model) -> check every [n] citation points to a real source (invalid ones are removed) -> save -> return.
Nothing here ever claims research happened when no search ran: with no provider configured the tools are not registered at all, and when every
search fails the run stops with ResearchUnavailableError instead of letting the model answer from memory.
"""
import json
import re
from datetime import datetime
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.errors import RecordNotFoundError, ResearchFetchError, ResearchNotConfiguredError, ResearchUnavailableError
from app.prompts.research_prompt import COMPARE_PROMPT, QUERY_PLAN_PROMPT, REPORT_PROMPT, REPORT_SHAPES
from app.repositories.owned import OwnedRepository
from app.research.reader import PageReader
from app.research.search import SearchProvider, SearchResult, clean_url, domain_of, search_many
from app.schemas import research as r
from app.services.llm_service import LLMProvider

DEPTH = {  # queries, results per query, max sources given to the writer
    "quick": (1, 6, 6),
    "standard": (3, 6, 12),
    "deep": (5, 8, 20),
}
CITE = re.compile(r"\[(\d{1,2}(?:\s*[,–-]\s*\d{1,2})*)\]")
SNIPPET_CHARS = {"quick": 900, "standard": 700, "deep": 600}


def number_sources(results: list[SearchResult], limit: int) -> list[r.SourceOut]:
    """Unique pages across all searches, numbered from 1, taking each search's top hits in turn so every query is represented."""
    out: list[r.SourceOut] = []
    seen: set[str] = set()
    queues = [list(res.hits) for res in results]
    while len(out) < limit and any(queues):
        for q in queues:
            while q and len(out) < limit:  # this search's next page that isn't already listed
                hit = q.pop(0)
                url = clean_url(hit.url)
                key = url.rstrip("/").lower()
                if key not in seen:
                    break
            else:
                continue
            seen.add(key)
            out.append(r.SourceOut(n=len(out) + 1, url=url, title=hit.title or domain_of(url), domain=domain_of(url),
                                   snippet=hit.snippet, published=hit.published))
    return out


def _expand(group: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", group):
        if re.search(r"[–-]", part):
            a, b = (int(x) for x in re.split(r"\s*[–-]\s*", part))
            nums.extend(range(a, b + 1) if 0 < b - a < 10 else [a, b])
        elif part.strip():
            nums.append(int(part))
    return nums


def fix_citations(text: str, valid: set[int], used: set[int]) -> str:
    """'[2, 9]' with only 1-5 valid -> '[2]'; a citation with no valid number is removed. Records the numbers that were used."""
    def repl(m: re.Match) -> str:
        nums = [n for n in dict.fromkeys(_expand(m.group(1))) if n in valid]
        used.update(nums)
        return "".join(f"[{n}]" for n in nums)
    return re.sub(r"\s+([.,;:])", r"\1", CITE.sub(repl, text)).strip() if text else text


def sources_block(sources: list[r.SourceOut], results: list[SearchResult], depth: str) -> str:
    chars = SNIPPET_CHARS.get(depth, 700)
    lines = ["<sources>"]
    for s in sources:
        date = f" (published {s.published})" if s.published else ""
        lines.append(f"[{s.n}] {s.title} — {s.domain}{date}\nURL: {s.url}\nExtract: {s.snippet[:chars] or '(no extract)'}\n")
    lines.append("</sources>")
    for res in results:
        if res.findings:
            lines.append(f"<search_findings query=\"{res.query[:200]}\">\n{res.findings[:3000]}\n</search_findings>")
    lines.append("The search findings name sources by website; cite them with the matching [n] from the numbered list.")
    return "\n".join(lines)


class ResearchService:
    def __init__(self, search: SearchProvider | None, reader: PageReader, repo: OwnedRepository, llm: LLMProvider, *, max_sources: int = 20) -> None:
        self._search, self._reader, self._repo, self._llm, self._max = search, reader, repo, llm, max_sources

    async def close(self) -> None:
        await self._reader.close()
        if self._search is not None and hasattr(self._search, "close"):
            await self._search.close()

    # ------------------------------------------------------------------ status
    @property
    def available(self) -> bool:
        return self._search is not None

    @property
    def provider(self) -> str | None:
        return getattr(self._search, "name", None) if self._search else None

    def status(self) -> r.ResearchStatusOut:
        if not self._search:
            return r.ResearchStatusOut(available=False, provider=None, note=ResearchNotConfiguredError.message)
        label = {"openai": "OpenAI web search", "tavily": "Tavily web search"}.get(self.provider or "", self.provider or "web search")
        return r.ResearchStatusOut(available=True, provider=self.provider, note=f"Searches the web live with {label}. Every claim links to its source.")

    def _need_search(self) -> SearchProvider:
        if not self._search:
            raise ResearchNotConfiguredError()
        return self._search

    # ------------------------------------------------------------------ research a question
    async def research(self, user_id: ObjectId, data: r.ResearchIn, *, today: str, idempotency_key: str | None = None) -> r.ReportOut:
        if idempotency_key and (done := await self._repo.find_one(user_id, {"idempotency_key": idempotency_key})):
            return self._out(done)
        search = self._need_search()
        n_queries, per_query, max_sources = DEPTH[data.depth]
        queries, recency = [data.question], data.recency_days
        if n_queries > 1:
            plan = await self._llm.structured(r.QueryPlan, [
                SystemMessage(content=QUERY_PLAN_PROMPT.format(today=today, n=n_queries)),
                HumanMessage(content=f"<question>\n{data.question}\n</question>")])
            queries = _unique([q for q in plan.queries if q.strip()] or [data.question])[:n_queries]
            recency = recency or plan.recency_days
        results, errors = await search_many(search, queries, max_results=per_query, recency_days=recency)
        sources = number_sources(results, min(max_sources, self._max))
        if not sources and not any(res.findings for res in results):
            raise ResearchUnavailableError(errors[0] if errors and len(errors) == len(queries) else
                                           "The web search found nothing for that. Try rephrasing the question.")
        shape, extra = REPORT_SHAPES[data.depth]
        draft = await self._write(r.ReportDraft, [
            SystemMessage(content=REPORT_PROMPT.format(today=today, shape=shape, extra=extra)),
            HumanMessage(content=f"<question>\n{data.question}\n</question>\n\n{sources_block(sources, results, data.depth)}")], sources)
        return await self._save_report(user_id, "research", data.question, draft, sources, queries, data.depth, len(errors), idempotency_key)

    # ------------------------------------------------------------------ compare options
    async def compare(self, user_id: ObjectId, data: r.CompareIn, *, today: str, idempotency_key: str | None = None) -> r.ReportOut:
        if idempotency_key and (done := await self._repo.find_one(user_id, {"idempotency_key": idempotency_key})):
            return self._out(done)
        search = self._need_search()
        focus = " ".join(filter(None, [", ".join(data.criteria), data.context or ""])).strip()
        queries = _unique([f"{' vs '.join(data.options)} comparison {data.context or ''}".strip()]
                          + [f"{o} {focus}".strip() for o in data.options])[:7]
        results, errors = await search_many(search, queries, max_results=6, recency_days=None)
        sources = number_sources(results, min(20, self._max))
        if not sources and not any(res.findings for res in results):
            raise ResearchUnavailableError(errors[0] if errors and len(errors) == len(queries) else "The web search found nothing to compare.")
        hint = f" when choosing {data.context}" if data.context else ""
        request = (f"Options (in this order): {', '.join(data.options)}\nCriteria: {', '.join(data.criteria) or '(choose them)'}\n"
                   f"Context: {data.context or '(none)'}")
        draft = await self._write(r.ComparisonDraft, [
            SystemMessage(content=COMPARE_PROMPT.format(today=today, context_hint=hint)),
            HumanMessage(content=f"<request>\n{request}\n</request>\n\n{sources_block(sources, results, 'standard')}")], sources)
        valid, used = {s.n for s in sources}, set()
        criteria = [c for c in (data.criteria or draft.criteria) if c][:8] or ["Overview"]
        by_option = {row.option.strip().lower(): row for row in draft.rows}
        rows = []
        for i, option in enumerate(data.options):
            row = by_option.get(option.lower()) or (draft.rows[i] if i < len(draft.rows) else None)
            cells = [fix_citations(c, valid, used) for c in (row.cells if row else [])][: len(criteria)]
            rows.append({"option": option, "cells": cells + ["Not found"] * (len(criteria) - len(cells))})
        comparison = r.ComparisonOut(criteria=criteria, rows=rows, verdict=fix_citations(draft.verdict, valid, used))
        report = r.ReportDraft(title=draft.title or f"{' vs '.join(data.options)}", summary=draft.summary, caveats=draft.caveats, follow_ups=draft.follow_ups)
        question = f"Compare {', '.join(data.options)}" + (f" ({data.context})" if data.context else "")
        return await self._save_report(user_id, "comparison", question, report, sources, queries, "standard", len(errors), idempotency_key,
                                       comparison=comparison, used=used)

    # ------------------------------------------------------------------ quick search (not saved)
    async def web_search(self, data: r.WebSearchIn) -> r.WebSearchOut:
        search = self._need_search()
        results, errors = await search_many(search, [data.query], max_results=8, recency_days=data.recency_days)
        if not results:
            raise ResearchUnavailableError(errors[0] if errors else None)
        res = results[0]
        return r.WebSearchOut(query=data.query, findings=res.findings, provider=search.name,
                              results=[r.WebSearchHitOut(n=i, url=h.url, title=h.title, domain=domain_of(h.url), snippet=h.snippet[:500])
                                       for i, h in enumerate(res.hits, start=1)])

    # ------------------------------------------------------------------ read one page
    async def read_page(self, user_id: ObjectId, data: r.ReadPageIn, *, today: str, idempotency_key: str | None = None) -> r.ReportOut:
        if idempotency_key and (done := await self._repo.find_one(user_id, {"idempotency_key": idempotency_key})):
            return self._out(done)
        try:
            page = await self._reader.fetch(data.url)
        except ResearchFetchError as exc:
            if not (getattr(exc, "blocked", False) and self._search):
                raise
            return await self._read_via_search(user_id, data, today=today, idempotency_key=idempotency_key)
        source = r.SourceOut(n=1, url=page.url, title=page.title or domain_of(page.url), domain=domain_of(page.url), snippet=page.text[:300])
        shape, extra = REPORT_SHAPES["page"]
        ask = f"\nThe user wants to know: {data.question}" if data.question else ""
        note = "\n(The page was cut off; only the first part is included.)" if page.truncated else ""
        draft = await self._llm.structured(r.ReportDraft, [
            SystemMessage(content=REPORT_PROMPT.format(today=today, shape=shape, extra=extra)),
            HumanMessage(content=f"<request>Summarise this page.{ask}</request>\n\n<sources>\n[1] {source.title} — {source.domain}\nURL: {page.url}\n"
                                 f"Page text:{note}\n{page.text}\n</sources>")])
        question = data.question or f"Summarise {source.domain}"
        return await self._save_report(user_id, "page", question, draft, [source], [], "page", 0, idempotency_key)

    async def _read_via_search(self, user_id: ObjectId, data: r.ReadPageIn, *, today: str, idempotency_key: str | None) -> r.ReportOut:
        """The site refuses automated readers, so ask the search provider (whose crawler follows the site's rules) about the page instead."""
        query = f"What does this page say: {data.url}" + (f" — {data.question}" if data.question else "")
        results, errors = await search_many(self._need_search(), [query], max_results=6, recency_days=None)
        sources = number_sources(results, 8)
        if not sources and not any(res.findings for res in results):
            raise ResearchFetchError("That site doesn't allow automated reading, and web search found nothing about the page.")
        _, extra = REPORT_SHAPES["quick"]
        ask = f" The user wants to know: {data.question}" if data.question else ""
        draft = await self._write(r.ReportDraft, [
            SystemMessage(content=REPORT_PROMPT.format(today=today, shape="summary of a web page", extra=extra)),
            HumanMessage(content=f"<request>Summarise the page {data.url}.{ask} Its site blocks direct reading, so use what the search found "
                                 f"about it.</request>\n\n{sources_block(sources, results, 'quick')}")], sources)
        draft.caveats = [f"{domain_of(data.url)} doesn't allow automated reading, so this summary comes from web search results about the page, "
                         "not the page itself."] + draft.caveats
        question = data.question or f"Summarise {domain_of(data.url)}"
        return await self._save_report(user_id, "page", question, draft, sources, [query], "page", len(errors), idempotency_key)

    async def _write(self, schema, messages: list, sources: list[r.SourceOut]):
        """Ask the model for the report; if it came back with no valid citation at all, ask once more, reminding it to cite."""
        draft = await self._llm.structured(schema, messages)
        valid = {s.n for s in sources}
        if not valid or _cites(draft, valid):
            return draft
        retry = await self._llm.structured(schema, [*messages, HumanMessage(content=(
            "Your previous answer had no citations. Rewrite it: end every factual sentence, key point and table cell with the [n] numbers of the "
            "sources above that support it. Leave out anything the sources don't support."))])
        return retry if _cites(retry, valid) else draft

    # ------------------------------------------------------------------ history
    async def list_reports(self, user_id: ObjectId, query: str | None = None, limit: int = 20) -> r.ReportListOut:
        flt: dict[str, Any] = {}
        if query and query.strip():
            pattern = re.escape(query.strip())
            flt = {"$or": [{"title": {"$regex": pattern, "$options": "i"}}, {"question": {"$regex": pattern, "$options": "i"}}]}
        docs = await self._repo.list(user_id, flt, sort="created_at", direction=-1, limit=limit)
        total = await self._repo.count(user_id, flt)
        return r.ReportListOut(total=total, items=[r.ReportSummaryOut(id=str(d["_id"]), kind=d["kind"], title=d["title"], question=d["question"],
                                                                      summary=d.get("summary", "")[:400], sources=len(d.get("sources", [])),
                                                                      created_at=d["created_at"]) for d in docs])

    async def get_report(self, user_id: ObjectId, ref: str) -> r.ReportOut:
        return self._out(await self._find(user_id, ref))

    async def delete_report(self, user_id: ObjectId, ref: str) -> r.ReportDeletedOut:
        doc = await self._find(user_id, ref)
        await self._repo.delete(user_id, doc["_id"])
        return r.ReportDeletedOut(id=str(doc["_id"]), title=doc["title"])

    async def _find(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        ref = ref.strip()
        if re.fullmatch(r"[0-9a-fA-F]{24}", ref):
            try:
                doc = await self._repo.get(user_id, ObjectId(ref))
            except InvalidId:
                doc = None
            if doc:
                return doc
        if ref.lower() in ("latest", "last", "recent", "most recent", "newest"):
            docs = await self._repo.list(user_id, {}, sort="created_at", direction=-1, limit=1)
        else:
            pattern = re.escape(ref)
            docs = await self._repo.list(user_id, {"$or": [{"title": {"$regex": pattern, "$options": "i"}},
                                                           {"question": {"$regex": pattern, "$options": "i"}}]},
                                         sort="created_at", direction=-1, limit=1)
        if not docs:
            raise RecordNotFoundError(f"I couldn't find a saved research report matching '{ref}'.")
        return docs[0]

    # ------------------------------------------------------------------ internals
    async def _save_report(self, user_id: ObjectId, kind: str, question: str, draft: r.ReportDraft, sources: list[r.SourceOut], queries: list[str],
                           depth: str, failed: int, idempotency_key: str | None, *, comparison: r.ComparisonOut | None = None,
                           used: set[int] | None = None) -> r.ReportOut:
        valid, used = {s.n for s in sources}, set(used or ())
        sections = [r.SectionOut(heading=s.heading.strip()[:200] or "Details", body=fix_citations(s.body, valid, used)) for s in draft.sections if s.body.strip()]
        doc = {
            "kind": kind, "question": question[:600], "title": (draft.title or question).strip()[:200],
            "summary": fix_citations(draft.summary, valid, used), "key_points": [fix_citations(k, valid, used) for k in draft.key_points if k.strip()],
            "sections": [s.model_dump() for s in sections], "caveats": [c for c in draft.caveats if c.strip()],
            "follow_ups": [f for f in draft.follow_ups if f.strip()][:3], "comparison": comparison.model_dump() if comparison else None,
            "sources": [{**s.model_dump(), "cited": s.n in used} for s in sources], "queries": queries, "depth": depth,
            "provider": self.provider or "", "searches_failed": failed,
        }
        if not used and kind != "page":
            doc["caveats"] = ["The answer could not be tied to specific sources; check the sources listed below before relying on it."] + doc["caveats"]
        if idempotency_key:
            doc["idempotency_key"] = idempotency_key
        saved = await self._repo.insert(user_id, doc)
        if saved is None and idempotency_key:  # a concurrent retry already saved it
            saved = await self._repo.find_one(user_id, {"idempotency_key": idempotency_key})
        return self._out(saved)

    @staticmethod
    def _out(d: dict[str, Any]) -> r.ReportOut:
        return r.ReportOut(id=str(d["_id"]), kind=d["kind"], question=d["question"], title=d["title"], summary=d.get("summary", ""),
                           key_points=d.get("key_points", []), sections=[r.SectionOut(**s) for s in d.get("sections", [])],
                           comparison=r.ComparisonOut(**d["comparison"]) if d.get("comparison") else None, caveats=d.get("caveats", []),
                           follow_ups=d.get("follow_ups", []), sources=[r.SourceOut(**s) for s in d.get("sources", [])], queries=d.get("queries", []),
                           depth=d.get("depth", "standard"), provider=d.get("provider", ""), searches_failed=d.get("searches_failed", 0),
                           created_at=d["created_at"])


def _cites(draft: Any, valid: set[int]) -> bool:
    """A report must cite at least one real source; a comparison table must cite one in at least half of its filled-in cells."""
    def cited(text: str) -> bool:
        return any(n in valid for m in CITE.finditer(text) for n in _expand(m.group(1)))
    if isinstance(draft, r.ComparisonDraft):
        cells = [c for row in draft.rows for c in row.cells if c.strip() and not c.strip().lower().startswith("not found")]
        return bool(cells) and sum(cited(c) for c in cells) * 2 >= len(cells)
    return cited(json.dumps(draft.model_dump(), ensure_ascii=False))


def _unique(items: list[str]) -> list[str]:
    seen, out = set(), []
    for x in items:
        k = " ".join(x.lower().split())
        if k and k not in seen:
            seen.add(k)
            out.append(" ".join(x.split()))
    return out


def local_today(now: datetime, tz: str) -> str:
    from zoneinfo import ZoneInfo
    try:
        return now.astimezone(ZoneInfo(tz)).strftime("%A %d %B %Y")
    except Exception:
        return now.strftime("%A %d %B %Y")

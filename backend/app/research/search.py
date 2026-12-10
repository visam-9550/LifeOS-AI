"""Web search providers for the Research agent.

A provider turns one query into a `SearchResult`: the provider's own short findings text (may be empty) and the web pages it found, each with a
URL and a snippet. Everything a provider returns is UNTRUSTED web content: it is only ever passed to the model as quoted data, never as
instructions, and every claim in a report must cite one of these URLs.

Providers:
  * OpenAIWebSearch: OpenAI's built-in `web_search` tool (Responses API). Works with the OpenAI key the app already uses.
  * TavilySearch: Tavily's search API (TAVILY_API_KEY). Returns page extracts, good for deeper reports.
"""
import asyncio
import re
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.errors import ResearchProviderError

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "fbclid"}


class SearchHit(BaseModel):
    url: str
    title: str = ""
    snippet: str = Field(default="", max_length=4000)
    published: str | None = None


class SearchResult(BaseModel):
    query: str
    findings: str = ""  # the provider's own summary of what it found (cites the hits); empty when the provider gives none
    hits: list[SearchHit] = []


class SearchProvider(Protocol):
    name: str

    async def search(self, query: str, *, max_results: int = 6, recency_days: int | None = None) -> SearchResult: ...


def clean_url(url: str) -> str:
    """Drop tracking parameters (e.g. the ?utm_source=openai OpenAI adds) and fragments so the same page is one source."""
    parts = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in TRACKING_PARAMS])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def domain_of(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


# ---------------------------------------------------------------- OpenAI web search
_OPENAI_INSTRUCTIONS = (
    "You are a web research assistant. Search the web for the query and report the relevant facts you found, as short factual paragraphs. "
    "Include concrete numbers, names and dates, and say when each fact was published or is valid for. Cite every fact with its source link. "
    "Report only what the sources say; if the sources disagree, say so. Do not give advice or opinions."
)


class OpenAIWebSearch:
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        from openai import AsyncOpenAI  # installed with langchain-openai

        self._client = AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=1)
        self._model = model

    async def close(self) -> None:
        await self._client.close()

    async def search(self, query: str, *, max_results: int = 6, recency_days: int | None = None) -> SearchResult:
        text = query if not recency_days else f"{query}\n(Prefer sources from the last {recency_days} days.)"
        try:
            resp = await self._client.responses.create(model=self._model, instructions=_OPENAI_INSTRUCTIONS, input=text,
                                                       tools=[{"type": "web_search"}])
        except Exception as exc:  # network, auth, quota or model errors: one search failing must not sink a whole report
            raise ResearchProviderError(f"Web search failed ({type(exc).__name__}).") from exc
        return parse_openai_response(query, resp, max_results)


def parse_openai_response(query: str, resp, max_results: int) -> SearchResult:
    """Findings text plus one hit per cited URL; a hit's snippet is the paragraph that cites it."""
    findings, hits, seen = "", [], {}
    for item in getattr(resp, "output", []) or []:
        if getattr(item, "type", "") != "message":
            continue
        for part in getattr(item, "content", []) or []:
            text = getattr(part, "text", "") or ""
            findings += text
            for ann in getattr(part, "annotations", []) or []:
                if getattr(ann, "type", "") != "url_citation" or not getattr(ann, "url", None):
                    continue
                url = clean_url(ann.url)
                start = text.rfind("\n", 0, getattr(ann, "start_index", 0) or 0) + 1
                end = text.find("\n", getattr(ann, "end_index", len(text)) or len(text))
                snippet = _strip_links(text[start:end if end != -1 else len(text)])
                if url in seen:
                    if snippet and snippet not in hits[seen[url]].snippet:
                        hits[seen[url]].snippet = (hits[seen[url]].snippet + " " + snippet)[:4000]
                    continue
                seen[url] = len(hits)
                hits.append(SearchHit(url=url, title=(getattr(ann, "title", "") or domain_of(url))[:300], snippet=snippet[:4000]))
    return SearchResult(query=query, findings=_strip_links(findings)[:8000], hits=hits[:max_results])


_MD_LINK = re.compile(r"\(\[([^\]]+)\]\((https?://[^)]+)\)\)|\[([^\]]+)\]\((https?://[^)]+)\)")


def _strip_links(text: str) -> str:
    """'fact ([mit.edu](https://...))' -> 'fact (mit.edu)': the URLs are kept separately as hits."""
    return _MD_LINK.sub(lambda m: f"({m.group(1)})" if m.group(1) else (m.group(3) or ""), text).strip()


# ---------------------------------------------------------------- Tavily
class TavilySearch:
    name = "tavily"
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, http: httpx.AsyncClient, timeout: float) -> None:
        self._key, self._http, self._timeout = api_key, http, timeout

    async def search(self, query: str, *, max_results: int = 6, recency_days: int | None = None) -> SearchResult:
        body = {"query": query, "max_results": max_results, "search_depth": "advanced", "include_answer": True, "chunks_per_source": 3}
        if recency_days:
            body["days"] = recency_days
            body["topic"] = "news"
        try:
            r = await self._http.post(self.URL, json=body, headers={"Authorization": f"Bearer {self._key}"}, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise ResearchProviderError("Web search could not be reached.") from exc
        if r.status_code in (401, 403):
            raise ResearchProviderError("The web search key (TAVILY_API_KEY) was rejected.")
        if r.status_code == 429:
            raise ResearchProviderError("Web search is limiting requests. Please wait a moment and try again.")
        if r.status_code >= 400:
            raise ResearchProviderError(f"Web search failed (HTTP {r.status_code}).")
        data = r.json()
        hits = [SearchHit(url=clean_url(x["url"]), title=(x.get("title") or domain_of(x["url"]))[:300], snippet=(x.get("content") or "")[:4000],
                          published=x.get("published_date")) for x in data.get("results", []) if x.get("url")]
        return SearchResult(query=query, findings=(data.get("answer") or "")[:8000], hits=hits[:max_results])


def build_search_provider(settings: Settings, http: httpx.AsyncClient) -> SearchProvider | None:
    choice = settings.research_search_provider
    tavily = settings.tavily_api_key.get_secret_value().strip() if settings.tavily_api_key else ""
    openai = settings.openai_api_key.get_secret_value().strip() if settings.openai_api_key else ""
    if choice == "tavily" or (choice == "auto" and tavily):
        return TavilySearch(tavily, http, settings.research_search_timeout_seconds) if tavily else None
    if choice == "openai" or (choice == "auto" and openai):
        return OpenAIWebSearch(openai, settings.research_search_model, settings.research_search_timeout_seconds) if openai else None
    return None


async def search_many(provider: SearchProvider, queries: list[str], *, max_results: int, recency_days: int | None) -> tuple[list[SearchResult], list[str]]:
    """Runs the queries in parallel. Returns the results that worked and the error text of those that failed."""
    out = await asyncio.gather(*(provider.search(q, max_results=max_results, recency_days=recency_days) for q in queries), return_exceptions=True)
    results = [r for r in out if isinstance(r, SearchResult)]
    errors = [str(r) for r in out if isinstance(r, BaseException)]
    for r in out:  # a programming error must surface, not hide as "search failed"
        if isinstance(r, BaseException) and not isinstance(r, (ResearchProviderError, asyncio.TimeoutError, httpx.HTTPError)):
            raise r
    return results, errors

"""In-memory web search for tests. Same contract as the real providers; no test ever reaches the internet."""
from app.core.errors import ResearchProviderError
from app.research.search import SearchHit, SearchResult


class FakeSearch:
    name = "fake"

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int | None]] = []
        self.fail: set[str] | bool = False  # True: every search fails; a set: queries that fail
        self.results: dict[str, SearchResult] = {}  # exact query -> result; otherwise a generated one

    async def search(self, query: str, *, max_results: int = 6, recency_days: int | None = None) -> SearchResult:
        self.calls.append((query, max_results, recency_days))
        if self.fail is True or (isinstance(self.fail, set) and query in self.fail):
            raise ResearchProviderError("Web search failed (simulated).")
        if query in self.results:
            return self.results[query]
        slug = "-".join(query.lower().split())[:40]
        return SearchResult(query=query, findings=f"Findings about {query} (example.org).", hits=[
            SearchHit(url=f"https://example.org/{slug}?utm_source=openai", title=f"{query} overview", snippet=f"Facts about {query}."),
            SearchHit(url=f"https://news.example.com/{slug}", title=f"{query} news", snippet=f"News on {query}.", published="2026-11-01"),
            SearchHit(url="https://shared.example.net/guide", title="Shared guide", snippet="A guide every search finds."),
        ][:max_results])

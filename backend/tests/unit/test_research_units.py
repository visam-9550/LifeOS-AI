"""Research building blocks: the SSRF guard, the page reader, HTML cleanup, citation repair, source numbering and OpenAI result parsing."""
import socket
from types import SimpleNamespace as NS

import httpx
import pytest

from app.core.errors import ResearchFetchError
from app.research import reader
from app.research.reader import PageReader, check_url, html_to_text
from app.research.search import SearchHit, SearchResult, build_search_provider, clean_url, parse_openai_response
from app.services.research_service import fix_citations, number_sources
from tests.conftest import make_settings


def fake_dns(monkeypatch, mapping: dict[str, list[str]]):
    async def getaddrinfo(host, port, type=0, **_):
        if host not in mapping:
            raise socket.gaierror("not found")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in mapping[host]]

    class Loop:
        def __init__(self): self.getaddrinfo = getaddrinfo
    monkeypatch.setattr(reader.asyncio, "get_running_loop", lambda: Loop())


# ---------------------------------------------------------------- SSRF guard
@pytest.mark.parametrize("url, why", [
    ("ftp://example.com/file", "Only http and https"),
    ("file:///etc/passwd", "Only http and https"),
    ("https://user:pw@example.com/", "user name or password"),
    ("https://example.com:8443/", "standard web ports"),
    ("http://localhost/", "private or local"),
    ("http://127.0.0.1/", "private or local"),
    ("http://10.0.0.5/", "private or local"),
    ("http://192.168.1.1/", "private or local"),
    ("http://169.254.169.254/latest/meta-data/", "private or local"),  # cloud metadata
    ("http://100.64.0.1/", "private or local"),  # carrier-grade NAT
    ("http://[::1]/", "private or local"),
    ("http://mixed.example/", "private or local"),  # one public and one private address is still refused
    ("http://nowhere.invalid/", "Couldn't find"),
])
async def test_check_url_refuses_unsafe_addresses(monkeypatch, url, why):
    fake_dns(monkeypatch, {"localhost": ["127.0.0.1"], "127.0.0.1": ["127.0.0.1"], "10.0.0.5": ["10.0.0.5"], "192.168.1.1": ["192.168.1.1"],
                           "169.254.169.254": ["169.254.169.254"], "100.64.0.1": ["100.64.0.1"], "::1": ["::1"],
                           "mixed.example": ["93.184.216.34", "10.1.1.1"], "example.com": ["93.184.216.34"]})
    with pytest.raises(ResearchFetchError) as err:
        await check_url(url)
    assert why in err.value.message


async def test_check_url_accepts_a_public_site(monkeypatch):
    fake_dns(monkeypatch, {"example.com": ["93.184.216.34"]})
    assert await check_url("https://example.com/a?b=1") == "https://example.com/a?b=1"


async def test_a_redirect_to_a_private_address_is_refused(monkeypatch):
    fake_dns(monkeypatch, {"public.example": ["93.184.216.34"], "internal.example": ["10.0.0.2"]})
    transport = httpx.MockTransport(lambda req: httpx.Response(302, headers={"location": "http://internal.example/secret"}))
    with pytest.raises(ResearchFetchError, match="private or local"):
        await PageReader(httpx.AsyncClient(transport=transport), max_bytes=10_000).fetch("https://public.example/")


async def test_reader_refuses_non_pages_and_cuts_long_ones(monkeypatch):
    fake_dns(monkeypatch, {"site.example": ["93.184.216.34"]})

    def handler(req):
        if req.url.path == "/file.pdf":
            return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
        return httpx.Response(200, text="word " * 5000, headers={"content-type": "text/plain"})
    pr = PageReader(httpx.AsyncClient(transport=httpx.MockTransport(handler)), max_bytes=1000)
    with pytest.raises(ResearchFetchError, match="not a web page"):
        await pr.fetch("https://site.example/file.pdf")
    page = await pr.fetch("https://site.example/long")
    assert page.truncated and len(page.text) <= 1000


def test_html_to_text_keeps_content_and_drops_scripts_and_page_chrome():
    title, text = html_to_text("<html><head><title> My  Page </title><style>p{}</style></head><body><header>Site</header><nav><a>Home</a></nav>"
                               "<h1>Heading</h1><p>First &amp; second.</p><script>alert(1)</script><ul><li>One</li><li>Two</li></ul>"
                               "<footer>(c) 2026</footer></body></html>")
    assert title == "My Page"
    assert text == "# Heading\nFirst & second.\nOne\nTwo"


# ---------------------------------------------------------------- citations and sources
def test_fix_citations_keeps_valid_numbers_and_records_them():
    used: set[int] = set()
    assert fix_citations("A [1]. B [2, 9]. C [3-5]. D [12] .", {1, 2, 3, 4}, used) == "A [1]. B [2]. C [3][4]. D."
    assert used == {1, 2, 3, 4}


def test_sources_are_unique_and_every_search_is_represented():
    a = SearchResult(query="a", hits=[SearchHit(url=f"https://a.example/{i}?utm_source=x") for i in range(5)])
    b = SearchResult(query="b", hits=[SearchHit(url="https://a.example/0"), SearchHit(url="https://b.example/1")])
    out = number_sources([a, b], 4)
    assert [s.url for s in out] == ["https://a.example/0", "https://b.example/1", "https://a.example/1", "https://a.example/2"]
    assert [s.n for s in out] == [1, 2, 3, 4] and out[1].domain == "b.example"


def test_clean_url_drops_tracking_and_fragments():
    assert clean_url("https://x.example/p?id=3&utm_source=openai&gclid=1#top") == "https://x.example/p?id=3"


def test_openai_results_become_hits_with_the_citing_paragraph_as_snippet():
    text = "Intro line.\nBatteries got denser in 2026 ([mit.edu](https://news.mit.edu/a?utm_source=openai)).\nAnother fact ([anl.gov](https://anl.gov/b))."
    i = text.index("([mit.edu]")
    j = text.index("([anl.gov]")
    resp = NS(output=[NS(type="web_search_call"), NS(type="message", content=[NS(text=text, annotations=[
        NS(type="url_citation", url="https://news.mit.edu/a?utm_source=openai", title="MIT News", start_index=i, end_index=i + 52),
        NS(type="url_citation", url="https://anl.gov/b", title="", start_index=j, end_index=len(text))])])])
    res = parse_openai_response("q", resp, 6)
    assert [(h.url, h.title) for h in res.hits] == [("https://news.mit.edu/a", "MIT News"), ("https://anl.gov/b", "anl.gov")]
    assert res.hits[0].snippet == "Batteries got denser in 2026 (mit.edu)."
    assert "https://" not in res.findings and "(mit.edu)" in res.findings


def test_provider_choice():
    import httpx as h
    http = h.AsyncClient()
    assert build_search_provider(make_settings(openai_api_key=None, tavily_api_key=None), http) is None
    assert build_search_provider(make_settings(openai_api_key="sk-x"), http).name == "openai"
    assert build_search_provider(make_settings(openai_api_key="sk-x", tavily_api_key="tv-x"), http).name == "tavily"
    assert build_search_provider(make_settings(openai_api_key="sk-x", tavily_api_key="tv-x", research_search_provider="openai"), http).name == "openai"
    assert build_search_provider(make_settings(openai_api_key="sk-x", research_search_provider="none"), http) is None

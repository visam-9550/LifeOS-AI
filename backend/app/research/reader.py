"""Fetch a public web page and turn it into readable text, safely.

Safety (the URL may come from the user, from a model, or from a search result):
  * http/https only, default ports 80/443 only, no credentials in the URL;
  * every hostname is resolved and EVERY address must be public: loopback, private, link-local (cloud metadata 169.254.169.254), carrier-grade NAT,
    multicast and reserved ranges are refused, so the server cannot be used to reach its own network (SSRF);
  * redirects are followed by hand (max 4) and each hop is checked again;
  * size and time limits; only HTML and plain text are read.
The page text is untrusted data: callers pass it to the model as quoted content, never as instructions.
"""
import asyncio
import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel

from app.core.errors import ResearchFetchError

MAX_REDIRECTS = 4
MAX_TEXT_CHARS = 24_000
# Many sites (Wikipedia among them) refuse bare library user agents; this identifies the reader the way browsers and crawlers do.
USER_AGENT = "Mozilla/5.0 (compatible; LifeOS-Research/1.0; personal research assistant)"
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


class PageText(BaseModel):
    url: str
    title: str = ""
    text: str = ""
    truncated: bool = False


def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved
                or addr.is_unspecified or (isinstance(addr, ipaddress.IPv4Address) and addr in _CGNAT))


async def check_url(url: str) -> str:
    """Raise ResearchFetchError unless `url` is a public http(s) address; returns the normalised URL."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        raise ResearchFetchError("That is not a valid web address.") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ResearchFetchError("Only http and https web addresses can be read.")
    if parts.username or parts.password:
        raise ResearchFetchError("Web addresses with a user name or password can't be read.")
    if parts.port not in (None, 80, 443):
        raise ResearchFetchError("Only standard web ports can be read.")
    host = parts.hostname
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        raise ResearchFetchError(f"Couldn't find the website {host}.") from None
    addresses = {info[4][0].split("%")[0] for info in infos}
    if not addresses or not all(_public(a) for a in addresses):
        raise ResearchFetchError("That address points to a private or local network, which can't be read.")
    return parts.geturl()


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "iframe", "template", "button"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "blockquote", "pre", "dd", "dt", "td", "th"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3") and not self._skip:
            self.parts.append("## " if tag != "h1" else "# ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    """(title, readable text) with scripts, styles and page chrome removed and whitespace collapsed."""
    p = _TextExtractor()
    try:
        p.feed(html)
        p.close()
    except Exception:  # malformed markup: keep what was parsed
        pass
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v ]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    text = "\n".join(ln for ln in lines if ln and ln not in ("#", "##"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return re.sub(r"\s+", " ", p.title).strip(), text.strip()


class PageReader:
    def __init__(self, http: httpx.AsyncClient, *, max_bytes: int, timeout: float = 20.0) -> None:
        self._http, self._max, self._timeout = http, max_bytes, timeout

    async def close(self) -> None:
        await self._http.aclose()

    async def fetch(self, url: str) -> PageText:
        current = await check_url(url)
        for _ in range(MAX_REDIRECTS + 1):
            try:
                async with self._http.stream("GET", current, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"},
                                             timeout=self._timeout, follow_redirects=False) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        current = await check_url(urljoin(current, r.headers["location"]))
                        continue
                    if r.status_code >= 400:
                        err = ResearchFetchError(f"The page answered with HTTP {r.status_code}.")
                        err.blocked = r.status_code in (401, 403, 429)  # the site refuses automated readers: callers may fall back to search
                        raise err
                    kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind and kind not in ("text/html", "application/xhtml+xml", "text/plain"):
                        raise ResearchFetchError(f"That link is not a web page ({kind}).")
                    body = bytearray()
                    truncated = False
                    async for chunk in r.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > self._max:
                            truncated = True
                            break
                    raw = bytes(body[: self._max]).decode(r.encoding or "utf-8", errors="replace")
            except httpx.TimeoutException:
                raise ResearchFetchError("The page took too long to load.") from None
            except httpx.HTTPError:
                raise ResearchFetchError("The page could not be loaded.") from None
            if kind == "text/plain":
                title, text = "", raw.strip()
            else:
                title, text = html_to_text(raw)
            if len(text) > MAX_TEXT_CHARS:
                text, truncated = text[:MAX_TEXT_CHARS], True
            if not text:
                raise ResearchFetchError("The page has no readable text (it may need JavaScript or a login).")
            return PageText(url=current, title=title[:300], text=text, truncated=truncated)
        raise ResearchFetchError("The page redirected too many times.")

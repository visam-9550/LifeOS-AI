"""Turns the HTML (or HTML-looking text) of an email into clean, readable plain text. Nothing here ever renders or executes markup.

What the output looks like, so the UI can present it like a mail client:
  * paragraphs are separated by one blank line, list items start with "- ", headings stand on their own line;
  * links become "text (https://url)" so they can be shown as links; a link whose text is the URL itself is kept once;
  * quoted earlier messages (blockquote, Gmail/Outlook quote blocks) become lines starting with "> ";
  * invisible padding characters used by marketing mail, scripts, styles, comments and hidden preheaders are removed.
"""
import html
import re
from html.parser import HTMLParser

# Zero-width and other invisible characters (preheader padding), soft hyphen, BOM, bidi marks.
_INVISIBLE = re.compile("[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮⁠-⁯ㅤ﻿ﾠ]")
_SKIP = {"script", "style", "head", "title", "noscript", "template", "svg", "iframe", "object", "embed", "applet", "button", "select", "option"}
_BLOCK = {"p", "div", "tr", "table", "ul", "ol", "section", "article", "header", "footer", "aside", "nav", "form", "pre", "address", "center", "main", "dl", "dt", "dd"}
_HEADING = {"h1", "h2", "h3", "h4", "h5", "h6"}
_LOOKS_LIKE_HTML = re.compile(r"<\s*(?:!doctype|html|head|body|div|table|tr|td|p|br|span|style|font|a|img|center|ul|li|meta|b|strong)\b[^>]*>", re.I)
_VOID = {"br", "hr", "img", "meta", "link", "input", "wbr", "area", "base", "col", "source"}
_HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|max-height\s*:\s*0|mso-hide\s*:\s*all|opacity\s*:\s*0(?![.\d])", re.I)


def looks_like_html(text: str) -> bool:
    """True when text that should be plain actually contains markup (several tags, not a stray '<')."""
    return len(_LOOKS_LIKE_HTML.findall(text[:20000])) >= 3


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.hidden: list[bool] = []  # per open element: does it hide its content?
        self.hide_depth = 0
        self.quote_stack: list[list[str]] = []
        self.quote_depths: list[int] = []  # element depth at which each open quote block started
        self.depth = 0
        self.href: list[str | None] = []
        self.link_text: list[list[str]] = []

    # ---- helpers
    @property
    def _buf(self) -> list[str]:
        return self.quote_stack[-1] if self.quote_stack else self.out

    def _emit(self, text: str) -> None:
        if self.skip or self.hide_depth:
            return
        (self.link_text[-1] if self.link_text else self._buf).append(text)

    def _break(self, lines: int = 1) -> None:
        if self.skip or self.hide_depth:
            return
        buf = self._buf
        have = 0  # newlines already at the end of the output: a break only adds what is missing
        for chunk in reversed(buf):
            stripped = chunk.rstrip("\n")
            have += len(chunk) - len(stripped)
            if stripped.strip():
                break
        if buf and have < lines:
            buf.append("\n" * (lines - have))

    # ---- parser callbacks
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        is_void = tag in _VOID
        hides = bool(_HIDDEN.search(a.get("style", ""))) or "hidden" in a or (a.get("aria-hidden") == "true" and tag == "div")
        if tag in _SKIP:
            self.skip += 1
            return
        if not is_void:
            self.depth += 1
            self.hidden.append(hides)
            if hides:
                self.hide_depth += 1
        if tag == "br":
            self._break()
        elif tag == "hr":
            self._break(2)
        elif tag == "blockquote" or (tag == "div" and "gmail_quote" in a.get("class", "")) or (tag == "div" and a.get("id") == "divRplyFwdMsg"):
            self._break(2)
            self.quote_stack.append([])
            self.quote_depths.append(self.depth)
        elif tag in _HEADING:
            self._break(2)
        elif tag in _BLOCK:
            self._break(2 if tag in ("p", "table", "ul", "ol") else 1)
        elif tag == "li":
            self._break()
            self._emit("- ")
        elif tag in ("td", "th"):
            self._emit(" ")
        elif tag == "a" and not (self.skip or self.hide_depth):
            self.href.append(a.get("href", "").strip())
            self.link_text.append([])
        elif tag == "img" and a.get("alt", "").strip() and not (self.skip or self.hide_depth):
            self._emit(f"[{a['alt'].strip()[:80]}]")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag in _VOID:
            return
        closing_quote = bool(self.quote_depths) and self.quote_depths[-1] == self.depth
        self.depth = max(0, self.depth - 1)
        if self.hidden and self.hidden.pop():
            self.hide_depth = max(0, self.hide_depth - 1)
        if closing_quote:
            self.quote_depths.pop()
            self._close_quote()
        elif tag == "a" and self.link_text:
            text = " ".join("".join(self.link_text.pop()).split())
            href = self.href.pop()
            self._emit(_link(text, href))
        elif tag in _HEADING or tag in ("p", "table", "ul", "ol"):
            self._break(2)
        elif tag in _BLOCK or tag == "li":
            self._break()

    def _close_quote(self) -> None:
        if not self.quote_stack:
            return
        body = "".join(self.quote_stack.pop())
        text = re.sub(r"\n{3,}", "\n\n", body).strip("\n")
        if text.strip():
            self._buf.append("\n\n" + "\n".join("> " + line if line.strip() else ">" for line in text.split("\n")) + "\n\n")

    def handle_data(self, data):
        self._emit(re.sub(r"\s+", " ", data))

    def handle_comment(self, data):
        pass

    def close(self):
        super().close()
        while self.quote_stack:
            self._close_quote()


def _link(text: str, href: str | None) -> str:
    if not href or not re.match(r"https?://", href, re.I):
        return text
    href = html.unescape(href)
    if not text:
        return href
    if text.rstrip("/").lower() in (href.rstrip("/").lower(), re.sub(r"^https?://", "", href, flags=re.I).rstrip("/").lower()):
        return text
    return f"{text} ({href})"


def clean_text(text: str) -> str:
    """Normalises text from any source: no invisible padding, no trailing blanks, at most one blank line in a row."""
    text = _INVISIBLE.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() if not line.lstrip().startswith(">") else re.sub(r"[ \t]+$", "", line) for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(markup: str) -> str:
    reader = _Reader()
    try:
        reader.feed(markup)
        reader.close()
        text = "".join(reader.out)
    except Exception:  # malformed HTML must never fail a read
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", markup)))
    return clean_text(re.sub(r"[ \t]*\n[ \t]*", "\n", text))

"""Context building and citation verification. The model may only cite excerpts it was given; anything else is removed."""
import re
from dataclasses import dataclass
from typing import Any

from app.learning.safety import strip_control

_MARK = re.compile(r"\[(\d{1,2})\]")


@dataclass(frozen=True)
class RetrievedChunk:
    n: int  # the citation number shown to the model
    chunk_id: str
    document_id: str
    title: str
    section: str | None
    text: str
    score: float
    vector_score: float
    lexical_score: float


def build_context(hits: list[RetrievedChunk]) -> str:
    """Excerpts as numbered, delimited DATA. Quote characters are neutralised so an excerpt cannot close its own tag."""
    blocks = []
    for h in hits:
        body = strip_control(h.text).replace("</document_excerpt>", "").replace("<document_excerpt", "")
        src = f"{h.title}" + (f" > {h.section}" if h.section else "")
        blocks.append(f'<document_excerpt id="{h.n}" source="{src.replace(chr(34), chr(39))}">\n{body}\n</document_excerpt>')
    return "\n".join(blocks)


def verify_citations(answer: str, hits: list[RetrievedChunk]) -> tuple[str, list[dict[str, Any]]]:
    """Keep only [n] markers that match a retrieved excerpt. Invented numbers are removed from the text, never returned."""
    by_n = {h.n: h for h in hits}
    used: list[int] = []

    def keep(m: re.Match) -> str:
        n = int(m.group(1))
        if n in by_n:
            if n not in used:
                used.append(n)
            return m.group(0)
        return ""  # a citation the model made up

    cleaned = re.sub(r"\s{2,}", " ", _MARK.sub(keep, answer)).strip()
    cites = [{"n": n, "document_id": by_n[n].document_id, "title": by_n[n].title, "section": by_n[n].section,
              "chunk_id": by_n[n].chunk_id, "snippet": " ".join(by_n[n].text.split())[:240]} for n in sorted(used)]
    return cleaned, cites

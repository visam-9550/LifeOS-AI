"""Text cleaning and configurable chunking.

Chunks follow the document's own structure (blank-line blocks, markdown headings, fenced code kept whole when it fits) and carry
provenance: position, section path, and the character range of the cleaned text they came from.
"""
import re
from dataclasses import dataclass

from app.learning.safety import strip_control

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass(frozen=True)
class Chunk:
    text: str
    position: int
    section: str | None
    char_start: int
    char_end: int


def clean_text(raw: str) -> str:
    text = strip_control(raw.replace("\r\n", "\n").replace("\r", "\n"))
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _blocks(text: str) -> list[tuple[int, int, str, str | None]]:
    """(start, end, block text, section) for each blank-line separated block; a fenced code block is one block."""
    out: list[tuple[int, int, str, str | None]] = []
    section_stack: list[tuple[int, str]] = []
    pos, buf, buf_start, in_fence = 0, [], 0, False

    def flush(end: int) -> None:
        nonlocal buf
        if buf:
            block = "\n".join(buf).strip()
            if block:
                out.append((buf_start, end, block, " > ".join(t for _, t in section_stack) or None))
        buf = []

    for line in text.split("\n"):
        line_end = pos + len(line)
        if _FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else _HEADING.match(line)
        if heading:
            flush(pos)
            level = len(heading.group(1))
            while section_stack and section_stack[-1][0] >= level:
                section_stack.pop()
            section_stack.append((level, heading.group(2)))
        if not line.strip() and not in_fence:
            flush(pos)
        else:
            if not buf:
                buf_start = pos
            buf.append(line)
        pos = line_end + 1
    flush(len(text))
    return out


def _split_long(block: str, size: int) -> list[str]:
    parts, current = [], ""
    for piece in re.split(r"(?<=[.!?])\s+|\n", block):
        if len(piece) > size:  # no natural break: hard cut
            if current:
                parts.append(current)
                current = ""
            parts += [piece[i:i + size] for i in range(0, len(piece), size)]
            continue
        if len(current) + len(piece) + 1 > size and current:
            parts.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        parts.append(current)
    return parts


def chunk_text(text: str, *, size: int, overlap: int) -> list[Chunk]:
    """Greedy packing of blocks up to `size` characters, with a word-aligned `overlap` carried into the next chunk."""
    overlap = min(overlap, size // 2)
    units: list[tuple[int, int, str, str | None]] = []
    for start, end, block, section in _blocks(text):
        if len(block) <= size:
            units.append((start, end, block, section))
        else:
            for part in _split_long(block, size):
                units.append((start, end, part, section))
    chunks: list[Chunk] = []
    cur: list[str] = []
    cur_len = 0
    cur_start = cur_end = 0
    cur_section: str | None = None
    tail = ""

    def emit() -> None:
        nonlocal cur, cur_len, tail
        body = "\n\n".join(cur).strip()
        if body:
            chunks.append(Chunk(text=(tail + " " + body).strip() if tail else body, position=len(chunks), section=cur_section,
                                char_start=cur_start, char_end=cur_end))
            tail = ""
            if overlap:
                cut = body[-overlap:]
                tail = cut[cut.find(" ") + 1:] if " " in cut else cut
        cur, cur_len = [], 0

    for start, end, block, section in units:
        if cur and cur_len + len(block) + 2 > size:
            emit()
        if not cur:
            cur_start, cur_section = start, section
        cur.append(block)
        cur_len += len(block) + 2
        cur_end = end
    emit()
    return chunks

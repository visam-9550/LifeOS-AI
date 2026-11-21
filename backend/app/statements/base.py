"""Statement parser contract. A parser turns text into candidate rows; it never decides what gets imported."""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, Protocol


class ParseError(Exception):
    """The file cannot be read as this format. The message is shown to the user, so it must not echo file contents."""


@dataclass
class ParsedRow:
    index: int  # 1-based position among the data rows of the file
    date: str | None  # ISO date, as written on the statement (no timezone shifting)
    description: str
    amount: Decimal | None  # always positive; `type` carries the direction
    type: Literal["expense", "income"] | None
    balance: Decimal | None = None
    issues: list[str] = field(default_factory=list)  # a row with issues cannot be approved until corrected


@dataclass
class ParseResult:
    rows: list[ParsedRow]
    warnings: list[str] = field(default_factory=list)  # file-level assumptions the user should check
    skipped_lines: int = 0


class StatementParser(Protocol):
    name: str
    formats: tuple[str, ...]  # file formats this parser reads, e.g. ("csv",)

    def parse(self, text: str, *, max_rows: int) -> ParseResult: ...

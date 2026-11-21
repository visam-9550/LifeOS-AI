"""Parser registry: formats map to parsers, so adding Excel or PDF later means registering a parser, nothing else."""
from app.statements.base import StatementParser
from app.statements.csv_parser import CsvStatementParser


class ParserRegistry:
    def __init__(self) -> None:
        self._by_format: dict[str, StatementParser] = {}

    def register(self, parser: StatementParser) -> None:
        for fmt in parser.formats:
            if fmt in self._by_format:
                raise ValueError(f"a parser for '{fmt}' is already registered")
            self._by_format[fmt] = parser

    def for_format(self, fmt: str) -> StatementParser | None:
        return self._by_format.get(fmt)

    @property
    def formats(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_format))


def default_registry() -> ParserRegistry:
    registry = ParserRegistry()
    registry.register(CsvStatementParser())
    return registry

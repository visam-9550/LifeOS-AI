"""CSV bank-statement parser (deterministic; no LLM).

Handles: preamble lines before the header, comma/semicolon/tab/pipe delimiters, differently named columns, separate debit/credit
columns OR a single signed amount (optionally with a Dr/Cr type column), ISO / day-first / month-first / textual dates, and
thousands separators in either style. Anything it cannot read confidently becomes an *issue on that row*; nothing is guessed
silently, and file-level assumptions are reported as warnings for the user to check.
"""
import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.statements.base import ParseError, ParsedRow, ParseResult

ROLES: dict[str, set[str]] = {
    "date": {"date", "transactiondate", "txndate", "valuedate", "postingdate", "bookingdate", "postdate", "trandate"},
    "description": {"description", "narration", "details", "particulars", "remarks", "transactiondetails", "memo", "payee",
                    "reference", "transactiondescription"},
    "debit": {"debit", "withdrawal", "withdrawals", "dr", "paidout", "debitamount", "moneyout", "withdrawalamt"},
    "credit": {"credit", "deposit", "deposits", "cr", "paidin", "creditamount", "moneyin", "depositamt"},
    "amount": {"amount", "amt", "transactionamount"},
    "type": {"type", "drcr", "crdr", "transactiontype", "debitcredit"},
    "balance": {"balance", "closingbalance", "runningbalance", "availablebalance"},
}
_EXPENSE_WORDS = {"dr", "debit", "d", "withdrawal", "expense", "out", "payment"}
_INCOME_WORDS = {"cr", "credit", "c", "deposit", "income", "in", "receipt"}
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
HEADER_SEARCH_LINES = 25
MAX_DESCRIPTION = 300


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def clean_text(value: str) -> str:
    return " ".join(_CONTROL.sub(" ", value).split())[:MAX_DESCRIPTION]


def parse_amount(raw: str) -> tuple[Decimal | None, str | None]:
    """(signed amount or None, problem or None). Understands (1,234.50), 1.234,56, 'Rs 500', and trailing Dr/Cr."""
    text = raw.strip()
    if not text:
        return None, None
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-") or text.endswith("-")
    suffix = re.search(r"(?i)\b(dr|cr)\.?\s*$", text)
    if suffix:
        negative = negative or suffix.group(1).lower() == "dr"
    digits = re.sub(r"(?i)[^0-9.,]", "", text)
    if not re.search(r"\d", digits):
        return None, "amount is not a number"
    if "," in digits and "." in digits:
        decimal_sep = "," if digits.rfind(",") > digits.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        digits = digits.replace(thousands, "").replace(decimal_sep, ".")
    elif "," in digits:
        digits = digits.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", digits) else digits.replace(",", ".")
    if digits.count(".") > 1 and not re.fullmatch(r"\d{1,3}(\.\d{3})+", digits):
        return None, "amount is not a number"
    if digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        value = Decimal(digits)
    except InvalidOperation:
        return None, "amount is not a number"
    if value != value.quantize(Decimal("0.01")):
        return None, "amount has more than two decimal places"
    return (-value if negative else value), None


def _date_patterns(values: list[str]) -> tuple[str, list[str]]:
    """Decide how numeric dates are ordered across the WHOLE file. Returns (order, warnings); order is 'dmy', 'mdy' or 'ymd'."""
    warnings: list[str] = []
    day_first = month_first = True
    numeric = 0
    for v in values:
        parts = re.split(r"[/.\-]", v.strip().split(" ")[0].split("T")[0])
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            continue
        if len(parts[0]) == 4:
            return "ymd", warnings
        a, b = int(parts[0]), int(parts[1])
        numeric += 1
        day_first &= a <= 31 and b <= 12
        month_first &= b <= 31 and a <= 12
    if numeric and day_first and month_first:
        warnings.append("Dates like 03/04/2026 can be day-first or month-first; they were read as day/month/year. Check the first few rows.")
    return ("mdy" if month_first and not day_first else "dmy"), warnings


def parse_date(raw: str, order: str, two_digit_seen: list[bool]) -> tuple[str | None, str | None]:
    text = raw.strip().split("T")[0] if "T" in raw and raw.strip()[:4].isdigit() else raw.strip()
    if not text:
        return None, "date is missing"
    try:
        textual = re.fullmatch(r"(\d{1,2})[ \-/]([A-Za-z]{3,9})[ \-/,]+(\d{2,4})", text)
        if textual:
            month = _MONTHS.get(textual.group(2)[:3].lower())
            year = int(textual.group(3))
            if month is None:
                return None, "date is not recognised"
            return date(year + 2000 if year < 100 else year, month, int(textual.group(1))).isoformat(), None
        textual_us = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", text)
        if textual_us and textual_us.group(1)[:3].lower() in _MONTHS:
            return date(int(textual_us.group(3)), _MONTHS[textual_us.group(1)[:3].lower()], int(textual_us.group(2))).isoformat(), None
        parts = re.split(r"[/.\-]", text.split(" ")[0])
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            if len(parts[0]) == 4:
                y, m, d = (int(p) for p in parts)
            else:
                a, b, y = int(parts[0]), int(parts[1]), int(parts[2])
                if y < 100:
                    y += 2000
                    two_digit_seen[0] = True
                d, m = (a, b) if order != "mdy" else (b, a)
            return date(y, m, d).isoformat(), None
    except ValueError:
        return None, "date is not a real calendar date"
    return None, "date is not recognised"


class CsvStatementParser:
    name = "csv"
    formats = ("csv",)

    def parse(self, text: str, *, max_rows: int) -> ParseResult:
        text = text.lstrip("﻿")
        if not text.strip():
            raise ParseError("The file has no content.")
        rows = list(csv.reader(io.StringIO(text), self._dialect(text)))
        header_at, columns = self._find_header(rows)
        warnings: list[str] = []
        skipped = header_at  # lines before the header (bank name, account number, period...)
        if header_at:
            warnings.append(f"{header_at} line(s) before the column headers were ignored.")
        body = [(n, r) for n, r in enumerate(rows[header_at + 1:], start=1) if any(c.strip() for c in r)]
        skipped += len(rows) - header_at - 1 - len(body)
        if len(body) > max_rows:
            raise ParseError(f"This file has more than {max_rows} transactions. Split it into smaller files.")
        if not body:
            raise ParseError("I found the column headers but no transaction rows below them.")

        dates = [self._cell(r, columns, "date") for _, r in body]
        order, date_warnings = _date_patterns([d for d in dates if d])
        warnings += date_warnings
        two_digit = [False]
        signed_only = "amount" in columns and "type" not in columns and "debit" not in columns and "credit" not in columns
        parsed = [self._row(i, r, columns, order, two_digit) for i, (_, r) in enumerate(body, start=1)]
        if two_digit[0]:
            warnings.append("Two-digit years were read as 20xx.")
        if signed_only:
            warnings.append("Amounts have signs only: negative was read as money out, positive as money in. Check the first few rows.")
        return ParseResult(rows=parsed, warnings=warnings, skipped_lines=skipped)

    # ------------------------------------------------------------------
    @staticmethod
    def _dialect(text: str):
        """Pick the delimiter that splits the most lines into the same number of columns. Unlike csv.Sniffer this is not
        confused by bank-name / account-number lines before the header, which contain few or no delimiters."""
        lines = [ln for ln in text.splitlines()[:60] if ln.strip()]
        best, best_score = ",", 0
        for candidate in (",", ";", "\t", "|"):
            counts = [ln.count(candidate) for ln in lines]
            common = max(set(c for c in counts if c > 0), key=counts.count, default=0)
            score = counts.count(common) if common else 0
            if score > best_score:
                best, best_score = candidate, score

        class Dialect(csv.excel):
            delimiter = best
        return Dialect

    @staticmethod
    def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
        for at, row in enumerate(rows[:HEADER_SEARCH_LINES]):
            columns: dict[str, int] = {}
            for position, cell in enumerate(row):
                key = _norm(cell)
                for role, names in ROLES.items():
                    if key in names and role not in columns:
                        columns[role] = position
            has_money = "amount" in columns or "debit" in columns or "credit" in columns
            if "date" in columns and has_money:
                return at, columns
        raise ParseError("I couldn't find a header row with a date column and amount (or debit/credit) columns. "
                         "Check that the file is a transaction export.")

    @staticmethod
    def _cell(row: list[str], columns: dict[str, int], role: str) -> str:
        position = columns.get(role)
        return row[position].strip() if position is not None and position < len(row) else ""

    def _row(self, index: int, row: list[str], columns: dict[str, int], order: str, two_digit: list[bool]) -> ParsedRow:
        issues: list[str] = []
        iso, problem = parse_date(self._cell(row, columns, "date"), order, two_digit)
        if problem:
            issues.append(problem)
        description = clean_text(self._cell(row, columns, "description"))
        amount, kind = self._money(row, columns, issues)
        balance, _ = parse_amount(self._cell(row, columns, "balance"))
        return ParsedRow(index=index, date=iso, description=description, amount=amount, type=kind,
                         balance=abs(balance) if balance is not None else None, issues=issues)

    def _money(self, row: list[str], columns: dict[str, int], issues: list[str]):
        debit, d_problem = parse_amount(self._cell(row, columns, "debit"))
        credit, c_problem = parse_amount(self._cell(row, columns, "credit"))
        single, a_problem = parse_amount(self._cell(row, columns, "amount"))
        if any((d_problem, c_problem, a_problem)):
            issues.append(next(p for p in (d_problem, c_problem, a_problem) if p))
            return None, None
        if "debit" in columns or "credit" in columns:
            has_debit, has_credit = bool(debit), bool(credit)
            if has_debit and has_credit:
                issues.append("both a debit and a credit amount are filled in")
                return None, None
            if has_debit:
                return abs(debit), "expense"
            if has_credit:
                return abs(credit), "income"
            if single:  # an amount column next to empty debit/credit cells
                return self._signed(single, self._cell(row, columns, "type"), issues)
            issues.append("no amount")
            return None, None
        if single is None:
            issues.append("no amount")
            return None, None
        return self._signed(single, self._cell(row, columns, "type"), issues)

    @staticmethod
    def _signed(value: Decimal, type_cell: str, issues: list[str]):
        if value == 0:
            issues.append("amount is zero")
            return None, None
        word = type_cell.strip().lower().rstrip(".")
        if word in _EXPENSE_WORDS:
            return abs(value), "expense"
        if word in _INCOME_WORDS:
            return abs(value), "income"
        if word:
            issues.append("the debit/credit marker is not recognised")
            return None, None
        return abs(value), ("expense" if value < 0 else "income")

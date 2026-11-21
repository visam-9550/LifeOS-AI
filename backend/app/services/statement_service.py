"""Statement ingestion: upload -> extract -> review -> import (idempotent) -> optional rollback.

Principles:
  * Nothing extracted is trusted: every row starts un-approved, problems stay on the row, and only rows the user approved are
    imported. An import never changes a row the user rejected or left undecided.
  * Parsing is deterministic. The LLM never sees the statement: at most a capped number of individual, cleaned descriptions
    may be offered for category suggestion (and the answer is validated against a closed list).
  * Import is safe to retry and to race: status changes are compare-and-set, each row has a unique import key, and an
    interrupted import resumes without duplicating records. Rollback soft-deletes exactly what a statement created.
"""
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.logging import audit
from app.models.finance import Transaction
from app.models.statements import ImportJob, Statement
from app.repositories.finance_repository import TransactionRepository
from app.repositories.statement_repository import ImportJobRepository, StatementRepository
from app.schemas import statements as s
from app.services.categorization_service import CategorizationService
from app.statements import (InvalidStatementFileError, ParseError, ParserRegistry, ParseResult, validate_upload)
from app.statements.validation import decode_text
from app.services.refs import choose_one, is_object_id
from app.storage import FileStoreError, LocalFileStore
from app.utils.finance_text import description_key, is_duplicate_match
from app.utils.periods import local_today

logger = logging.getLogger("lifeos.statements")

LLM_ROW_BUDGET = 50  # at most this many distinct merchants per extraction may be offered to the LLM for a category suggestion
REVIEWABLE = ["extracted", "in_review", "import_failed"]
IMPORTABLE = ["extracted", "in_review", "import_failed"]
DELETABLE = ["uploaded", "extracted", "in_review", "failed", "rolled_back"]
FAR_FUTURE_DAYS = 366


class StatementNotFoundError(NotFoundError):
    code, message = "statement_not_found", "Statement not found."


class DuplicateStatementError(AppError):
    status_code, code, message = 409, "duplicate_statement", "You already uploaded this file."


class StatementStateError(AppError):
    status_code, code, message = 409, "invalid_statement_state", "That isn't possible in the statement's current state."


class StatementRowError(Exception):
    """A single review update could not be applied (reported back per row; the other updates still apply)."""


@dataclass
class ImportResult:
    statement: Statement
    imported: int
    already_imported: int
    skipped: dict[str, int]
    failed: int


def count_rows(rows: dict[str, dict[str, Any]]) -> dict[str, int]:
    statuses = [r["status"] for r in rows.values()]
    counts = {name: statuses.count(name) for name in ("pending", "invalid", "duplicate", "approved", "rejected", "imported", "rolled_back")}
    counts["total"] = len(rows)
    counts["needs_category"] = sum(1 for r in rows.values() if r["status"] in ("pending", "duplicate") and not r.get("category"))
    return counts


class StatementService:
    def __init__(self, *, settings: Settings, statements: StatementRepository, jobs: ImportJobRepository,
                 transactions: TransactionRepository, categorization: CategorizationService, files: LocalFileStore,
                 parsers: ParserRegistry) -> None:
        self._settings = settings
        self._statements = statements
        self._jobs = jobs
        self._tx = transactions
        self._cat = categorization
        self._files = files
        self._parsers = parsers

    # ------------------------------------------------------------------ upload
    async def upload(self, user_id: ObjectId, filename: str | None, content_type: str | None, data: bytes, currency: str) -> Statement:
        checked = validate_upload(filename, content_type, data, max_bytes=self._settings.statement_max_bytes)
        if self._parsers.for_format(checked.format) is None:
            raise InvalidStatementFileError(f"Supported formats: {', '.join(self._parsers.formats)}.")
        existing = await self._statements.find_by_hash(user_id, checked.sha256)
        if existing:
            raise DuplicateStatementError(f"You already uploaded this file as '{existing.filename}'.",
                                          details=[{"id": str(existing.id), "status": existing.status}])
        key = await self._files.save(str(user_id), data)
        try:
            statement = await self._statements.create(user_id, {
                "filename": checked.filename, "format": checked.format, "size_bytes": checked.size, "sha256": checked.sha256,
                "encoding": checked.encoding, "storage_key": key, "currency": currency})
        except Exception:
            await self._files.delete(key)  # never leave an orphan file behind
            raise
        audit("statement_uploaded", user_id=str(user_id), statement_id=str(statement.id), size=checked.size, format=checked.format)
        return statement

    # ------------------------------------------------------------------ reads
    async def get(self, user_id: ObjectId, statement_id: ObjectId) -> Statement:
        found = await self._statements.get(user_id, statement_id)
        if found is None:  # also the answer for another user's statement: existence is never revealed
            raise StatementNotFoundError()
        return found

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int) -> tuple[list[Statement], int]:
        return await self._statements.list_page(user_id, page=page, page_size=page_size)

    async def resolve(self, user_id: ObjectId, ref: str) -> Statement:
        """A statement by id, or by words from its file name (exactly one must match)."""
        if is_object_id(ref):
            return await self.get(user_id, ObjectId(ref.strip()))
        items, _ = await self._statements.list_page(user_id, page=1, page_size=100)
        needle = ref.strip().lower()
        return choose_one([x for x in items if needle in x.filename.lower()], ref, "statement", lambda x: x.filename)

    async def _job(self, user_id: ObjectId, statement_id: ObjectId) -> ImportJob:
        job = await self._jobs.get_by_statement(user_id, statement_id)
        if job is None:
            raise StatementStateError("This statement has not been extracted yet.")
        return job

    async def rows(self, user_id: ObjectId, statement_id: ObjectId, *, status: str | None, page: int, page_size: int) -> s.RowsPage:
        await self.get(user_id, statement_id)
        job = await self._job(user_id, statement_id)
        ordered = sorted(job.rows.values(), key=lambda r: r["index"])
        if status:
            ordered = [r for r in ordered if r["status"] == status]
        window = ordered[(page - 1) * page_size: page * page_size]
        return s.RowsPage(items=[s.StatementRowOut(**r) for r in window], total=len(ordered), page=page, page_size=page_size,
                          has_more=page * page_size < len(ordered))

    # ------------------------------------------------------------------ extract
    async def extract(self, user_id: ObjectId, tz: str, statement_id: ObjectId) -> Statement:
        """Read the stored file and create the rows to review. Idempotent: an already-extracted statement is returned as is."""
        statement = await self.get(user_id, statement_id)
        if statement.status not in ("uploaded", "failed"):
            return statement
        parser = self._parsers.for_format(statement.format)
        if parser is None:
            raise InvalidStatementFileError("No reader is available for this file format.")
        try:
            text, _ = decode_text(await self._files.read(statement.storage_key))
            result = parser.parse(text, max_rows=self._settings.statement_max_rows)
        except (ParseError, FileStoreError) as exc:
            message = str(exc) if isinstance(exc, ParseError) else "The stored file could not be read. Please upload it again."
            await self._statements.transition(user_id, statement_id, ["uploaded", "failed"], "failed", {"error": message})
            raise InvalidStatementFileError(message) from exc
        rows, notes = await self._build_rows(user_id, tz, statement, result)
        job, _ = await self._jobs.create(user_id, statement_id, rows)  # an existing job (race) wins: its rows are the truth
        await self._statements.transition(user_id, statement_id, ["uploaded", "failed"], "extracted", {
            "parser": parser.name, "row_counts": count_rows(job.rows), "warnings": result.warnings + notes, "error": None})
        counts = count_rows(job.rows)
        audit("statement_extracted", user_id=str(user_id), statement_id=str(statement_id), rows=counts["total"],
              invalid=counts["invalid"], duplicates=counts["duplicate"])
        return await self.get(user_id, statement_id)

    async def _build_rows(self, user_id: ObjectId, tz: str, statement: Statement, result: ParseResult) -> tuple[dict[str, dict], list[str]]:
        today = local_today(tz)
        notes: list[str] = []
        usable = [p for p in result.rows if p.date and not p.issues]
        existing: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
        if usable:
            days = [date.fromisoformat(p.date) for p in usable if p.date]
            found, truncated = await self._tx.scan(user_id, start=(min(days) - timedelta(days=1)).isoformat(),
                                                   end=(max(days) + timedelta(days=1)).isoformat(), include_pending=True)
            for t in found:
                existing[(t.type, t.currency)].append(t)
            if truncated:
                notes.append("You have more transactions in this period than could be checked, so duplicate detection may be incomplete.")
        budget, cache, rows = LLM_ROW_BUDGET, {}, {}
        for parsed in result.rows:
            row = self._base_row(parsed, statement.currency, today)
            if not row["issues"]:
                key, kind = row["description_key"], row["type"]
                if (key, kind) not in cache:
                    found_cat = await self._cat.suggest(user_id, key, kind, allow_llm=False)
                    if found_cat is None and key and budget > 0:
                        budget -= 1
                        found_cat = await self._cat.suggest(user_id, key, kind, allow_llm=True)
                    cache[(key, kind)] = found_cat
                if (suggestion := cache[(key, kind)]):
                    row.update(category=suggestion.category, subcategory=suggestion.subcategory, category_source=suggestion.source,
                               category_confidence=suggestion.confidence)
                row["duplicate_of"] = [str(t.id) for t in self._matches(existing[(kind, statement.currency)], row)][:3]
                if row["duplicate_of"]:
                    row["status"] = "duplicate"
            rows[str(parsed.index)] = row
        if budget == 0:
            notes.append("Some descriptions were not categorized automatically; choose their categories while reviewing.")
        return rows, notes

    @staticmethod
    def _base_row(p, currency: str, today: date) -> dict[str, Any]:
        issues = list(p.issues)
        if p.date and date.fromisoformat(p.date) > today + timedelta(days=FAR_FUTURE_DAYS):
            issues.append("date is more than a year in the future")
        return {"index": p.index, "date": p.date, "description": p.description, "description_key": description_key(p.description),
                "amount": str(p.amount) if p.amount is not None else None, "type": p.type,
                "balance": str(p.balance) if p.balance is not None else None, "currency": currency, "category": None,
                "subcategory": None, "category_source": None, "category_confidence": None, "category_recognized": True,
                "status": "invalid" if issues else "pending", "duplicate_of": [], "issues": issues, "edited": False,
                "category_edited": False, "transaction_id": None}

    @staticmethod
    def _matches(candidates: list[Transaction], row: dict[str, Any]) -> list[Transaction]:
        day, amount = date.fromisoformat(row["date"]), Decimal(row["amount"])
        return [t for t in candidates if t.amount == amount and abs((date.fromisoformat(t.occurred_on) - day).days) <= 1
                and is_duplicate_match(t.description_key, row["description_key"])]

    # ------------------------------------------------------------------ review
    async def review(self, user_id: ObjectId, tz: str, statement_id: ObjectId, data: s.ReviewIn) -> tuple[Statement, int, list[s.RowError]]:
        statement = await self.get(user_id, statement_id)
        if statement.status not in REVIEWABLE:
            raise StatementStateError(f"A statement that is {statement.status.replace('_', ' ')} can't be reviewed.")
        job = await self._job(user_id, statement_id)
        rows = {k: dict(v) for k, v in job.rows.items()}
        changed: dict[int, dict[str, Any]] = {}
        errors: list[s.RowError] = []
        for update in data.updates:
            row = rows.get(str(update.index))
            if row is None:
                errors.append(s.RowError(index=update.index, message="There is no such row."))
            elif row["status"] in ("imported", "rolled_back"):
                errors.append(s.RowError(index=update.index, message=f"This row is already {row['status'].replace('_', ' ')}."))
            else:
                try:
                    rows[str(update.index)] = changed[update.index] = await self._apply(user_id, statement, row, update)
                except StatementRowError as exc:
                    errors.append(s.RowError(index=update.index, message=str(exc)))
        if data.approve_all_valid:
            for row in rows.values():
                if row["status"] == "pending" and row.get("category") and not row["issues"]:
                    row["status"] = "approved"
                    changed[row["index"]] = row
        applied = 0
        for index, row in changed.items():
            if await self._jobs.set_row(user_id, job.id, index, row):
                applied += 1
            else:
                errors.append(s.RowError(index=index, message="This row was imported in the meantime and can't be changed."))
        if applied:
            await self._statements.transition(user_id, statement_id, ["extracted"], "in_review")
        await self._statements.set_fields(user_id, statement_id, {"row_counts": count_rows(rows)})
        audit("statement_reviewed", user_id=str(user_id), statement_id=str(statement_id), applied=applied, errors=len(errors))
        return await self.get(user_id, statement_id), applied, errors

    async def _apply(self, user_id: ObjectId, statement: Statement, row: dict[str, Any], u: s.RowUpdate) -> dict[str, Any]:
        row = dict(row)
        corrected = False
        if u.date is not None:
            row["date"], corrected = u.date[:10], True
        if u.description is not None:
            row["description"] = " ".join(u.description.split())
            row["description_key"] = description_key(row["description"])
            corrected = True
        if u.amount is not None:
            row["amount"], corrected = str(u.amount), True
        if u.type is not None:
            row["type"], corrected = u.type, True
        if u.category is not None:
            slug, implied, recognized = await self._cat.resolve_full(user_id, u.category)
            sub = await self._cat.resolve_sub(user_id, slug, u.subcategory) if u.subcategory else implied
            row.update(category=slug, subcategory=sub, category_source="user", category_confidence=1.0,
                       category_recognized=recognized, category_edited=True)
        elif u.subcategory is not None and row.get("category"):
            row["subcategory"] = await self._cat.resolve_sub(user_id, row["category"], u.subcategory)
        if corrected:  # a corrected row is re-checked from scratch and must be approved again
            row["edited"] = True
            row["issues"] = self._issues(row)
            row["duplicate_of"] = []
            if row["issues"]:
                row["status"] = "invalid"
            else:
                near = await self._tx.near(user_id, type=row["type"], currency=row["currency"],
                                           start=(date.fromisoformat(row["date"]) - timedelta(days=1)).isoformat(),
                                           end=(date.fromisoformat(row["date"]) + timedelta(days=1)).isoformat())
                row["duplicate_of"] = [str(t.id) for t in self._matches(near, row)][:3]
                row["status"] = "duplicate" if row["duplicate_of"] else "pending"
        if u.action == "approve":
            if row["status"] == "invalid" or row["issues"]:
                raise StatementRowError("Fix this row's problems before approving it.")
            if not row.get("category"):
                raise StatementRowError("Choose a category before approving this row.")
            row["status"] = "approved"
        elif u.action == "reject":
            row["status"] = "rejected"
        elif u.action == "reset":
            row["status"] = "invalid" if row["issues"] else ("duplicate" if row["duplicate_of"] else "pending")
        return row

    @staticmethod
    def _issues(row: dict[str, Any]) -> list[str]:
        issues = []
        if not row.get("date"):
            issues.append("date is missing")
        elif date.fromisoformat(row["date"]) > local_today("UTC") + timedelta(days=FAR_FUTURE_DAYS):
            issues.append("date is more than a year in the future")
        if not row.get("amount"):
            issues.append("no amount")
        if not row.get("type"):
            issues.append("choose whether this is an expense or income")
        return issues

    # ------------------------------------------------------------------ import
    async def import_rows(self, user_id: ObjectId, tz: str, statement_id: ObjectId) -> ImportResult:
        statement = await self.get(user_id, statement_id)
        if statement.status == "imported":  # a repeated request after success is answered, never re-run
            job = await self._job(user_id, statement_id)
            done = sum(1 for r in job.rows.values() if r["status"] == "imported")
            return ImportResult(statement, 0, done, self._skipped(job.rows), 0)
        if statement.status == "importing":
            raise StatementStateError("An import of this statement is already running.")
        if statement.status not in IMPORTABLE:
            raise StatementStateError(f"A statement that is {statement.status.replace('_', ' ')} can't be imported.")
        job = await self._job(user_id, statement_id)
        if not any(r["status"] == "approved" for r in job.rows.values()):
            raise StatementStateError("No rows are approved yet. Approve the rows you want to import first.")
        if not await self._statements.transition(user_id, statement_id, IMPORTABLE, "importing"):
            raise StatementStateError("An import of this statement is already running.")  # lost the race to another request
        imported = already = failed = 0
        try:
            fresh = await self._job(user_id, statement_id)
            for row in sorted((r for r in fresh.rows.values() if r["status"] == "approved"), key=lambda r: r["index"]):
                outcome = await self._import_row(user_id, tz, statement_id, fresh.id, row)
                imported += outcome == "created"
                already += outcome == "existing"
                failed += outcome == "failed"
        except Exception:
            extra: dict[str, Any] = {"error": "The import was interrupted. You can run it again; nothing is duplicated."}
            try:  # show the truth about what was imported before the interruption
                extra["row_counts"] = count_rows((await self._job(user_id, statement_id)).rows)
            except Exception:
                logger.exception("could not refresh row counts after an interrupted import")
            await self._statements.transition(user_id, statement_id, ["importing"], "import_failed", extra)
            logger.exception("statement import interrupted")
            raise
        final = await self._job(user_id, statement_id)
        status = "import_failed" if failed else "imported"
        await self._statements.transition(user_id, statement_id, ["importing"], status, {
            "row_counts": count_rows(final.rows), "error": f"{failed} row(s) could not be imported. Run the import again." if failed else None})
        await self._learn_from_corrections(user_id, final)
        audit("statement_imported", user_id=str(user_id), statement_id=str(statement_id), imported=imported, already=already, failed=failed)
        return ImportResult(await self.get(user_id, statement_id), imported, already, self._skipped(final.rows), failed)

    async def _import_row(self, user_id: ObjectId, tz: str, statement_id: ObjectId, job_id: ObjectId, row: dict[str, Any]) -> str:
        key = f"{statement_id}:{row['index']}"
        fields = {"type": row["type"], "amount": Decimal(row["amount"]), "currency": row["currency"], "category": row["category"],
                  "subcategory": row["subcategory"], "category_source": row["category_source"] or "user",
                  "category_confidence": row["category_confidence"] if row["category_confidence"] is not None else 1.0,
                  "category_recognized": row["category_recognized"], "description": row["description"] or None,
                  "description_key": row["description_key"], "notes": None, "occurred_on": row["date"], "timezone": tz,
                  "status": "posted", "source": {"type": "import", "statement_id": str(statement_id), "import_job_id": str(job_id)},
                  "import_key": key, "attachments": [{"statement_id": str(statement_id), "row": row["index"]}]}
        try:
            created = await self._tx.create(user_id, fields)
            outcome = "created"
            transaction_id = created.id
        except DuplicateKeyError:  # an earlier run already imported this row: resume without duplicating it
            existing = await self._tx.find_by_import_key(user_id, key)
            if existing is None:
                return "failed"
            outcome, transaction_id = "existing", existing.id
        await self._jobs.set_row_fields(user_id, job_id, {row["index"]: {"status": "imported", "transaction_id": str(transaction_id)}})
        return outcome

    async def _learn_from_corrections(self, user_id: ObjectId, job: ImportJob) -> None:
        """Categories the user chose during review teach rules for FUTURE transactions (history is never rewritten)."""
        for row in job.rows.values():
            if row["status"] == "imported" and row.get("category_edited") and row.get("category_recognized") and row["description_key"]:
                await self._cat.learn(user_id, row["description_key"], row["category"], row["subcategory"])

    @staticmethod
    def _skipped(rows: dict[str, dict[str, Any]]) -> dict[str, int]:
        return {name: sum(1 for r in rows.values() if r["status"] == name) for name in ("pending", "invalid", "duplicate", "rejected")}

    # ------------------------------------------------------------------ rollback and delete
    async def rollback(self, user_id: ObjectId, statement_id: ObjectId) -> tuple[Statement, int]:
        statement = await self.get(user_id, statement_id)
        if statement.status == "rolled_back":
            return statement, 0
        if statement.status not in ("imported", "import_failed"):
            raise StatementStateError("Only an imported statement can be rolled back.")
        removed = await self._tx.rollback_import(user_id, str(statement_id))
        job = await self._job(user_id, statement_id)
        await self._jobs.set_row_fields(user_id, job.id, {r["index"]: {"status": "rolled_back"}
                                                          for r in job.rows.values() if r["status"] == "imported"})
        refreshed = await self._job(user_id, statement_id)
        await self._statements.transition(user_id, statement_id, ["imported", "import_failed"], "rolled_back",
                                          {"row_counts": count_rows(refreshed.rows), "error": None})
        audit("statement_rolled_back", user_id=str(user_id), statement_id=str(statement_id), transactions=removed)
        return await self.get(user_id, statement_id), removed

    async def delete(self, user_id: ObjectId, statement_id: ObjectId) -> None:
        statement = await self.get(user_id, statement_id)
        if statement.status not in DELETABLE:
            raise StatementStateError("Roll back an imported statement before deleting it.")
        await self._jobs.delete_for_statement(user_id, statement_id)
        await self._statements.delete(user_id, statement_id)
        await self._files.delete(statement.storage_key)
        audit("statement_deleted", user_id=str(user_id), statement_id=str(statement_id))

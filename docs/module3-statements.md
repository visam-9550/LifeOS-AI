# Module 3 – Phase 5: financial statement ingestion

Status: implemented and tested with synthetic CSV files. **CSV only.** Excel, PDF and image statements are refused with a clear
message (see "Not supported yet"). Verified against the in-memory Mongo fake only: real-MongoDB behaviour of the new indexes is
covered by tests that are skipped here.

## Pipeline

```
upload ──► validate ──► private storage ──► extract (deterministic parse) ──► categorize ──► duplicate check
                                                                                   │
        rolled_back ◄── rollback ◄── imported ◄── import (approved rows only) ◄── user review (edit / approve / reject)
```

Nothing is trusted and nothing is imported automatically. Every extracted row starts un-approved; problems stay on the row; only
rows the user approved become transactions.

## States (one state machine, on the statement)

`uploaded → extracted → in_review → importing → imported`, plus `import_failed` (resumable), `rolled_back` and `failed` (unreadable).
All transitions are atomic compare-and-set, so two requests can never both run an import.

## What each step guarantees

| Step | Guarantees |
|---|---|
| Upload | Extension, declared type, **actual content signature** (a renamed PDF/ZIP/image/executable/HTML is refused), NUL bytes, UTF-8/Windows-1252 only, size limit (5 MB default), SHA-256 of the bytes. The same file cannot be uploaded twice (per user). The file name is sanitized and never used as a path. |
| Storage | Written under `STATEMENT_STORAGE_DIR` with a server-generated key (`<user id>/<random>.dat`); keys are validated and resolved inside the root, so path traversal is impossible; mode 0600 where supported; never served by the web server. |
| Extract | Pure parsing, no LLM. Handles preamble lines, `,` `;` tab `|` delimiters, renamed columns (Narration, Withdrawal Amt., ...), debit/credit columns or one signed amount (optionally with Dr/Cr), ISO / day-first / month-first / textual dates, `1,234.56` and `1.234,56`. Anything unreadable becomes an **issue on that row**; assumptions (date order, sign meaning, 2-digit years, ignored lines) are shown as warnings. Max 5,000 rows. Idempotent: extracting again returns the same rows. |
| Categorize | The user's learned rules, then built-in keyword rules, then (optionally) the LLM for **at most 50 distinct merchants** per statement. The LLM sees one cleaned description at a time (letters only: no amounts, dates or account numbers), never the statement, and its answer must be in the closed category list. Rows without a confident category need the user to choose one before approval. |
| Duplicate check | One scan of the user's existing transactions around the statement's dates; a row with the same type, currency and amount within one day and a similar description is marked `duplicate` (the user may still approve it). Edited rows are re-checked. |
| Review | Edit date, description, amount, type, category, subcategory; approve, reject or reset; `approve_all_valid` approves only pending rows that already have a category (never duplicates or invalid rows). A corrected row must be approved again. Imported rows cannot be edited. |
| Import | Approved rows only. Each row has a unique `import_key` (`<statement>:<row>`), so retries, races and crash-resumes never duplicate a record. Row status is saved as it goes, so an interrupted import (`import_failed`) shows the truth and resumes from where it stopped. Categories the user chose while reviewing teach rules for **future** transactions. |
| Rollback | Soft-deletes exactly the transactions the statement created (history kept, import keys freed). Idempotent. A rolled-back file may be uploaded again. |
| Delete | Removes the stored file, rows and record; refused for an imported statement (roll back first). |

## API (all `/api/v1/finance/statements`, cookie auth, CSRF on writes, ownership enforced)

| Method | Path | Notes |
|---|---|---|
| POST | `/` | multipart: `file`, `currency` (applies to every row). Rate limited. The only route allowed a large request body. |
| GET | `/`, `/{id}`, `/{id}/rows?status=&page=&page_size=` | list, detail with row counts and warnings, paginated rows |
| POST | `/{id}/extract` | idempotent; unreadable files mark the statement `failed` with a user-safe reason |
| POST | `/{id}/review` | `{updates: [{index, action?, date?, description?, amount?, type?, category?, subcategory?}], approve_all_valid}`; per-row errors are reported, the rest still apply |
| POST | `/{id}/import` | approved rows only; repeating it is safe |
| POST | `/{id}/rollback`, DELETE `/{id}` | |

The finance agent has two **read-only** actions, `LIST_STATEMENTS` and `GET_STATEMENT_STATUS`. Approving and importing are not agent
actions: they stay explicit user operations.

## Configuration and deployment

`STATEMENT_STORAGE_DIR` (default `data/statements`), `STATEMENT_MAX_BYTES` (5 MB), `STATEMENT_MAX_ROWS` (5000).
New dependency: `python-multipart` (FastAPI file uploads). Docker: the image creates `/app/data/statements` owned by the app user and
`docker-compose.yml` mounts a `statements-data` volume there. Back this volume up like the database: it holds the user's uploaded files.

## Adding another format

Implement `StatementParser` (`name`, `formats`, `parse(text, max_rows) -> ParseResult`), add the extension to
`app/statements/validation.py`, and register it in `default_registry()`. Review, import and rollback need no changes. A binary format
(Excel/PDF) additionally needs a reader dependency and a bytes-based parse path.

## Not supported yet (by design)

* Excel (`.xlsx`) and PDF statements: need parsing libraries; PDFs have no standard layout and will always need per-bank rules plus the review step.
* Image statements: need OCR (a system binary such as Tesseract).
* Files at rest are not encrypted by the application (use an encrypted volume). Descriptions are stored and returned as plain text and never evaluated; a client that exports them to a spreadsheet must neutralize leading `=`, `+`, `-`, `@`.
* A statement has one currency; multi-currency statements must be split.

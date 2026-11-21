# Module 3 – AI Personal Finance Agent: assessment and plan

Written before implementation, after reading Modules 1 and 2. Status: see "Progress" at the end.

## 1. What already exists (reuse, do not rebuild)

Module 2 Phase 2 already shipped a working Finance agent. Module 3 **extends** it.

| Area | Exists today | Module 3 action |
|---|---|---|
| Framework | Agent/tool registries, validated plans, permission categories, confirmation, idempotent execution, audit log | Reuse unchanged. New actions are new `ToolSpec`s. |
| Finance agent | 11 actions (`CREATE_EXPENSE/INCOME`, `UPDATE/DELETE_TRANSACTION`, `LIST_TRANSACTIONS`, `CREATE/UPDATE_BUDGET`, `GET_BUDGET_STATUS`, `GENERATE_EXPENSE_REPORT`, `CREATE_SAVINGS_GOAL`, `LIST_SAVINGS_GOALS`) | Extend inputs/outputs; add actions. Keep names so stored plans and tests stay valid. |
| Money | `Money`/`Fixed2` (Decimal, 2dp, Decimal128 in Mongo), no float, no currency conversion | Reuse. All new arithmetic uses `Decimal`. |
| Persistence | `financial_transactions`, `budgets`, `savings_goals` + repositories, soft delete, revisions | Extend documents (additive fields with defaults, so existing data stays valid). |
| REST | `/finance/transactions` (POST/GET/PATCH/DELETE), `/finance/budgets` (POST/GET), `/finance/reports` | Add the missing routes; keep existing ones. |
| Time | User timezone preference, local-date periods, DST-safe utilities | Reuse for all period resolution. |
| Safety | Pre-persistence `screen` hook, ownership scoping, typed errors, redaction | Reuse. Statement text gets the same treatment. |

## 2. Gaps against the Module 3 brief

| # | Gap | Where it lands |
|---|---|---|
| G1 | Transactions lack status, notes, source/provenance, category confidence/source, subcategory, timezone context, import references | Phase 1 |
| G2 | No amount filter, no description search, no `GET /transactions/{id}` | Phase 1 |
| G3 | No duplicate detection | Phase 1 (manual) and Phase 5 (imports) |
| G4 | Categories are a small alias table; no taxonomy, user-defined categories, subcategories, confidence, LLM help or learning from corrections | Phase 2 |
| G5 | Budgets lack alert thresholds, active flag, PATCH, period comparison, subcategory roll-up | Phase 3 |
| G6 | No analytics service: summary, trends, MoM, savings rate, average daily spend, recurring detection; a silent 10,000-row scan cap | Phase 4 |
| G7 | No statement ingestion at all (upload, storage, parsing, review, import, rollback) | Phase 5 |
| G8 | No insights engine; goals lack update, contributions, completion, monthly estimate | Phase 6 |
| G9 | No Finance workspace in the frontend and no chart library | Phase 7 (done: `/finance`, hand-written SVG charts, 7 tabs) |
| G10 | LangSmith tracing was not implemented | Phase 9 (done: off by default, env-driven, startup status, privacy note; `docs/module3-security.md`) |
| G11 | Phase 2's `GENERATE_EXPENSE_REPORT` overlaps with the new analytics | Kept for compatibility; documented overlap |

## 3. Architecture decisions

* **No separate finance LangGraph.** The brief asks for a graph only where stateful orchestration adds value. Single operations are tool calls inside the existing Module 2 graph. The one stateful workflow (statement import) is a **persisted job state machine** (`uploaded → extracted → in_review → importing → imported | failed | rolled_back`), which survives restarts and user review pauses and is simpler and safer than an in-memory graph.
* **Layout follows existing conventions** (`models/`, `schemas/`, `repositories/`, `services/`, `tools/finance/`, `api/v1/`), not the suggested `agents/finance/` tree. New services: `categorization_service`, `analytics_service`, `recurring_service`, `budget_service` (split out of `finance_service`), `statement_service` + `statements/` parsers, `insights_service`.
* **Numbers are deterministic, words are optional.** All aggregation happens in Python `Decimal`. An LLM may only (a) suggest a category from a closed list, using the description alone, and (b) later phrase an insight whose facts are already computed. Both have deterministic fallbacks.
* **"No data" is not "zero".** Every analytics response carries `has_data`, counts, first/last date, `period_in_progress` and a `truncated` flag.
* **Explicit-record rule stays.** Writes need an explicit request (Module 2 permission layer). The optional "auto expense-capture policy" is **not** implemented; it would weaken that guarantee. Mentioning spending never records it.
* **Statement text never goes to an LLM wholesale.** Parsing is deterministic. Only individual, truncated, redacted descriptions may be sent for category suggestion, as quoted data with a closed answer set. Uploaded content is treated as untrusted.
* **No money movement, no bank access.** There are no payment tools; docs and replies say tracking only.

## 4. Database design

All documents are `user_id`-scoped; money is Decimal128; dates are local ISO dates with the zone stored.

**`financial_transactions` (extended, additive):** `subcategory`, `category_source` (`user|rule|learned|llm|default|legacy`), `category_confidence` (0–1), `category_recognized`, `description` (original, preserved), `description_key` (normalized), `notes`, `timezone`, `status` (`posted|pending`), `source` (`{type: manual|agent|api|import, conversation_id?, execution_id?, statement_id?, import_job_id?}`), `import_key` (unique per user when present: makes imports idempotent), `attachments` (statement references).
Indexes added: `(user_id, deleted_at, description_key)`, partial unique `(user_id, import_key)`.

**`financial_categories` (new):** user-defined categories/subcategories `{user_id, slug, name, parent_slug, kind: expense|income|both}`, unique `(user_id, slug)`. System categories live in code.
**`category_rules` (new):** rules learned from *approved* corrections `{user_id, pattern_key, category, subcategory, hits}`, unique `(user_id, pattern_key)`. A correction never rewrites historical transactions.
**`budgets` (extended):** `alert_thresholds` (default `[80, 100]`), `active`, `effective_from`.
**`savings_goals` (extended):** `status`, `contributions[]`, monthly-contribution estimate computed on read.
**`financial_statements` (new, Phase 5):** upload metadata, validated MIME/extension/size/hash, storage key, state, provenance.
**`statement_import_jobs` (new, Phase 5):** parsed rows with review state, duplicates, user edits, counts, idempotency key, rollback info.
**`financial_insights` (new, Phase 6):** generated insights with supporting data, period, calculation, limitations; idempotent per `(user, type, period)`.

## 5. API plan (all `/api/v1/finance`, cookie auth, CSRF on writes)

Existing routes stay. Added or extended:

| Phase | Routes |
|---|---|
| 1 | `GET /transactions/{id}`; `GET /transactions` gains `q`, `min_amount`, `max_amount`, `status`; `POST /transactions` returns `409 possible_duplicate` unless `allow_duplicate` |
| 2 | `GET/POST /categories`, `PATCH/DELETE /categories/{slug}`, `GET /categories/suggest` |
| 3 | `PATCH /budgets/{id}`, `GET /budgets/{id}/history` |
| 4 | `GET /analytics/summary`, `/analytics/trends`, `/analytics/categories`, `/analytics/recurring` |
| 5 | `POST/GET /statements`, `POST /statements/{id}/extract`, `/review`, `/import`, `/rollback` |
| 6 | `GET /analytics/insights`; `POST/GET/PATCH /goals`, `POST /goals/{id}/contributions` |

New agent actions: `CREATE_CATEGORY`, `LIST_CATEGORIES`, `GET_SPENDING_SUMMARY`, `GET_FINANCIAL_SUMMARY`, `GET_SPENDING_TRENDS`, `DETECT_RECURRING`, `GET_BUDGET_HISTORY`, `UPDATE_SAVINGS_GOAL`, `ADD_TO_SAVINGS_GOAL`, `GET_FINANCIAL_INSIGHTS` (plus statement actions that only start/describe a job; approval stays in the UI/API).

## 6. Phased plan

1. Transaction model, filters, duplicate detection, audit logging.
2. Categorization (taxonomy, rules, LLM suggestion, learned corrections, user categories).
3. Budgets (thresholds, PATCH, history, roll-up).
4. Deterministic analytics (summary, trends, categories, recurring, data-availability).
5. Statement ingestion (CSV first; parser registry; validation, storage, review, idempotent import, rollback).
6. Insights and goals.
7. Frontend Finance workspace.
8. Module 1/2 integration pass (hand-off, planner prompt, evals). **Done**: live `available` in hand-off metadata, connectivity note in the response prompt (stale "Finance not connected" removed), finance rules in the planner prompt, 8 finance eval cases added (not run: need a live LLM key).
9. Security review, observability (LangSmith), load and failure tests, docs.

## 7. Decisions that need the owner (blockers for later phases, not for 1–4)

| Decision | Needed for | Default if no answer |
|---|---|---|
| New backend dependency `python-multipart` (FastAPI file upload) | Phase 5 | Required: no upload without it |
| Excel (`.xlsx`) and PDF parsing libraries (e.g. `openpyxl`, `pypdf`/`pdfplumber`) | Phase 5 | Ship CSV only; parser registry makes adding the rest a contained change |
| OCR for image statements (needs a system binary such as Tesseract) | Phase 5 | Not implemented; images rejected with a clear message |
| File storage location (local volume vs object storage) | Phase 5 | Local directory outside the web root, configurable, documented Docker volume |
| Chart approach: add a charting library, or hand-written accessible SVG | Phase 7 | Hand-written SVG (no new dependency) |
| LangSmith: API key and project name, and `langsmith` as a direct dependency | Phase 9 | Tracing off unless configured; code paths ready |

## 8. Risks

* Real planner/LLM quality is still unmeasured (no live key tested in earlier phases). Categorization suggestions are therefore advisory, thresholded, and always have a deterministic fallback.
* Python-side aggregation is bounded (10,000 rows per scan). The limit is surfaced as `truncated`, never silent. A Mongo aggregation path is a later optimisation.
* PDF statements have no standard layout; any PDF parser will need per-bank rules and will mis-extract some files. Hence the mandatory review step before import.
* Real MongoDB is still unavailable in this environment: new queries are verified on the fake only, plus skipped real-index tests.

## 9. Progress

| Phase | Status | Notes |
|---|---|---|
| 1 Transactions | Done | Provenance, status, notes, filters (text, amount, status), `GET /transactions/{id}`, duplicate detection (409 `possible_duplicate`, override with `allow_duplicate`), audit events with ids only, truncation reported instead of silent. |
| 2 Categorization | Done | Taxonomy in code; user categories/subcategories; order: stated > learned > keyword rule > optional LLM (closed list, cleaned description only, thresholded) > ask. Corrections teach future rules only. |
| 3 Budgets | Done | `BudgetService`; thresholds, active flag, PATCH, subcategory scope, history across periods, "no records" vs "spent nothing". |
| 4 Analytics | Done | Summary, trends, category breakdown, recurring detection; frozen-clock tests; no LLM in any amount. Agent actions: `GET_SPENDING_SUMMARY`, `GET_SPENDING_TRENDS`, `GET_CATEGORY_BREAKDOWN`, `DETECT_RECURRING`. |
| 5 Statements | Done (CSV only) | Upload validation by content, private storage, parser registry, extraction with per-row issues, review, idempotent import, rollback. See `docs/module3-statements.md`. Excel/PDF/OCR not built (section 7 defaults). |
| 6 Insights and goals | Done | `GoalService` (contributions, auto-completion, monthly estimate, on-track), `InsightsService` (8 deterministic detectors with minimum-data rules), optional grounded AI explanations, dismissal. See `docs/module3-insights-goals.md`. |
| 7 Frontend | Not started (chart approach pending) | |
| 8 Integration | Not started | |
| 9 Hardening, LangSmith | Not started | |

Notes found while building: a category the user types that is not in the taxonomy is kept as typed (flagged `category_recognized: false`) rather than
rejected; periods with no records never report a percentage change; budgets on a subcategory count only that subcategory.
`GENERATE_EXPENSE_REPORT` (Module 2 Phase 2) still exists and overlaps with `GET_SPENDING_SUMMARY`; it is kept for compatibility.

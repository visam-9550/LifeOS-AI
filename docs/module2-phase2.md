# Module 2 – Phase 2: Internal specialist agents

Status: implemented and tested against an in-memory MongoDB fake and a scripted LLM. **Not yet verified against a real MongoDB or a
live LLM** (see "Verification gaps"). Email, Calendar, Research and Shopping are Phase 3 and remain unavailable.

Planner, Finance, Learning and Memory now execute real, persistent operations through the Phase 1 framework (planning →
authorization → optional confirmation → execution → verification), and the same data is reachable through REST.

## Agents and actions

| Agent | Actions (category) | Notes |
|---|---|---|
| Planner | `CREATE_TASK` `UPDATE_TASK` `COMPLETE_TASK` `CREATE_PLAN` `CREATE_REMINDER` `UPDATE_REMINDER` `CANCEL_REMINDER` (B) · `DELETE_TASK` (C, confirmation) · `LIST_TASKS` `GET_UPCOMING_TASKS` `LIST_REMINDERS` (A) | Date-only due dates mean end of that local day. Task history is an append-only log. |
| Finance | `CREATE_EXPENSE` `CREATE_INCOME` `UPDATE_TRANSACTION` `CREATE_BUDGET` `UPDATE_BUDGET` `CREATE_SAVINGS_GOAL` (B) · `DELETE_TRANSACTION` (C) · `LIST_TRANSACTIONS` `GET_BUDGET_STATUS` `GENERATE_EXPENSE_REPORT` `LIST_SAVINGS_GOALS` (A) | Exact `Decimal` (stored as `Decimal128`); 2 decimals; currency required; **never converted or mixed**. |
| Learning | `CREATE_LEARNING_GOAL` `GENERATE_ROADMAP` `CREATE_STUDY_PLAN` `UPDATE_LEARNING_PROGRESS` `COMPLETE_LESSON` `CREATE_QUIZ` `EVALUATE_QUIZ` (B) · `GET_LEARNING_PROGRESS` `LIST_LEARNING_GOALS` (A) | Roadmaps/quizzes are LLM-generated (`origin: "generated"`) and never count as progress; study plans are arithmetic over the roadmap (`origin: "derived"`); only user events count. Quiz grading is deterministic and the answer key is never returned before an attempt. |
| Memory | `SAVE_MEMORY` `UPDATE_MEMORY` `DELETE_MEMORY` (B) · `RETRIEVE_MEMORY` `SEARCH_MEMORIES` (A) | Explicit requests only; provenance (conversation, execution, consent); duplicates not re-stored; same-topic conflicts are refused, not overwritten; sensitive data refused; soft delete + 30-day purge; 200-per-user cap. |

Items are referred to by id **or words from their title/description**. A reference must resolve to exactly one item: no match →
`record_not_found`, several → `ambiguous_reference` listing the candidates. User text is regex-escaped, never used as a pattern.

## Behaviour worth knowing

* **Reminders are stored but not delivered yet.** They carry an IANA zone and a computed UTC `next_run_at` (local wall-clock time, so
  "20:00" stays 20:00 across daylight-saving changes; nonexistent times move forward, ambiguous ones use the first occurrence).
  Nothing fires them until the Phase 6 scheduler exists, so every reminder reply says so (`REMINDER_DELIVERY_ACTIVE = False` in
  `planner_service.py`). A recurring reminder with no time defaults to 09:00 and says that it did.
* **Timezone** is a user preference (`preferences.timezone`, default `UTC`, validated against IANA names, settable through
  `PATCH /users/me`). It is passed to tools and to the planning prompt. Added dependency: `tzdata` (Windows and slim images have no tz database).
* **Sensitive data never reaches an execution record.** Tools can declare a `screen` hook that runs during planning, before the plan
  is persisted. Memory uses it, so a refused password/card/key appears in no `executions`, `execution_plans`, tool log or memory
  document, and is not echoed in the reply. (The user's own chat message is stored by Module 1, as before.)
* **A budget is a plan, not a transaction**; reports and budget status use only recorded transactions and say so.
* Planning failures are persisted as `FAILED` executions with a user-safe error (no inputs).
* Describe/render hooks are cosmetic: a faulty hook falls back to plain text and can never crash planning or turn a success into a failure.

## New collections (all `user_id`-scoped)

`tasks`, `reminders`, `financial_transactions`, `budgets` (unique per user/category/currency/period), `savings_goals`, `learning_goals`,
`learning_progress` (event log: `lesson_completed`, `hours_logged`, `quiz_created`, `quiz_attempt`), `memories` (TTL on `purge_at`).
Dates in finance are local calendar dates as ISO strings; everything else is UTC datetimes. Indexes: `Database._ensure_domain_indexes`.

## REST (all `/api/v1`, cookie auth, CSRF on writes, ownership enforced; same schemas/services as the tools)

| Group | Endpoints |
|---|---|
| Planner | `POST/GET /tasks`, `PATCH/DELETE /tasks/{id}`, `POST /tasks/{id}/complete`; `POST/GET /reminders`, `PATCH/DELETE /reminders/{id}`, `POST /reminders/{id}/cancel` |
| Finance | `POST/GET /finance/transactions` (`?kind=expense\|income`), `PATCH/DELETE /finance/transactions/{id}`, `POST/GET /finance/budgets`, `GET /finance/reports` |
| Learning | `POST/GET /learning/goals`, `POST /learning/roadmaps` (LLM, rate-limited), `GET /learning/progress` |
| Memory | `POST/GET /memories`, `PATCH/DELETE /memories/{id}` |

Amounts are returned as strings with exactly two decimals (`"500.00"`). JSON numbers are accepted using their shortest decimal text
(`500.5` → `500.50`); more than two decimals, zero/negative values, NaN and non-ISO currencies are rejected.
Direct REST writes are the user acting explicitly, so they do not use the confirmation flow (a UI should confirm destructive actions itself).

## Changes to Module 1

* `UserPreferences.timezone` (additive); `load_user_context` adds `timezone` to the classifier context.
* The Module 1 hand-off tests now disable the specialists that became executable (`DISABLED_AGENTS`), so they keep testing the unchanged
  hand-off path; the exact-preferences assertion in `test_auth.py` gained `timezone`.
* `MessageResponse` whitelists the new `execution` metadata key.

## Tests

Backend: **306 passed, 3 skipped** (the skips need a real MongoDB: index checks for the Phase 1 and Phase 2 collections).
New: recurrence/DST/money (`tests/unit/test_recurrence.py`), sensitive data, planner, finance, memory, learning, cross-agent scenarios
(brief scenarios 1, 2, 3, 7, 8 (partial), 9), isolation and authentication for every endpoint group.
Frontend: typecheck and lint clean, 44 unit tests passed (e2e not run).

## Verification gaps

* No real MongoDB: `$regex`/`$push`/Decimal128/TTL/unique-index behaviour is exercised only on the fake plus the skipped real-index tests.
* No live LLM: planning with real structured output, roadmap and quiz generation are untested against a provider. A model that returns
  weak plans is caught by validation (typed errors) but not measured. Execution evals are still to do.
* Lint/type checking for Python is not available (`ruff`, `mypy` not installed).

## Not done in Phase 2 (and why)

* Course management (needs the Research agent: Phase 3/4); scenario 8 currently creates the goal and reports Research as unavailable.
* Injecting memories into ordinary chat answers (memory is read through the Memory agent only).
* Reminder delivery, recurring-task generation and other background work: Phase 6.
* Frontend screens for these data sets: Phase 5.

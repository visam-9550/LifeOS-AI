# Module 3: security review, resilience and operations (Phase 9)

## What was reviewed
Every finance route (transactions, budgets, goals, categories and rules, analytics, insights, statements) and the tool layer behind the assistant.

| Area | Finding | Evidence |
|---|---|---|
| Ownership | Every repository query carries `user_id`; another user's ids behave as nonexistent (404) on all 16 item routes, and their data never appears in lists, search, analytics or insights | `tests/api/test_finance_security.py` |
| Authentication / CSRF | All finance routes answer 401 without a session; writes without the CSRF token are rejected and change nothing | same file |
| Injection | Operator-style input (`{"$ne": null}`) in ids, search and body fields is rejected or treated as plain text | same file |
| Error leakage | Not-found responses contain no stack, collection or user detail | same file |
| Money | Decimal everywhere in the backend; the UI only formats strings and does no arithmetic | Phases 1-7 tests, `frontend/lib/money.ts` |
| Uploads | Extension and content-signature checks, 5 MB cap, sanitised names, private storage, never served back | `tests/api/test_finance_statements.py` |
| Destructive actions | Delete, rollback and import need an explicit confirmation in the UI; assistant writes of category C need confirmation | Phase 5/7 tests |
| No money movement | No tool or route moves money; goals only record progress | tool registry |

## Resilience tests (`tests/api/test_finance_resilience.py`)
- Six concurrent identical budget creations produce exactly one budget.
- Six concurrent identical transactions produce exactly one record.
- 3000 transactions are summarised (summary + trends) correctly and within 10 s in the in-process test harness. This is a sanity bound, not a production benchmark; the fake database is not MongoDB.
- A failing language model never turns recording a transaction into a server error.
- Already covered earlier: concurrent imports and contributions, interrupted import resume, failing insight explanations, scans that hit the 10,000-document cap say so instead of under-counting.

## Observability (LangSmith)
Off by default. Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT` to turn it on; no code change or new dependency is needed (`langsmith` already arrives through `langchain-core`). The app logs the state at startup and warns if tracing is on without a key.

**Privacy:** traces contain prompts, which include financial descriptions and amounts. Enabling tracing sends that data to LangSmith. Keep it off for real user data unless that is acceptable under your privacy policy, or add redaction first.

## Known limits (not fixed, stated plainly)
- Duplicate and uniqueness races are tested against the in-process fake database. The three real-MongoDB integration tests are skipped here; run them against a real instance before relying on concurrency guarantees.
- Rate limiting is per process (in-memory); behind several workers each has its own counters.
- Only CSV statements are supported (no Excel, PDF or OCR).
- Browser e2e (Playwright) tests were not updated or run for the Finance page.

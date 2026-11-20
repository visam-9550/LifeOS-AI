# Module 2 – Implementation Assessment (pre-implementation)

Status: assessment (written before implementation). **Phase 1 is now implemented: see `docs/module2-phase1.md`.** B1 and B3 are resolved (B2: rotate the key yourself).
Written for: the LifeOS AI maintainers, as the checkpoint before Phase 1.

## 0. Blockers found in Module 1 (resolve before Phase 1)

| # | Finding | Evidence | Impact |
|---|---|---|---|
| B1 | `intent_classifier.py` does `import pprint` and then calls `pprint(...)` (line 58). `pprint` is a module, so the call raises `TypeError`. | Baseline run: **27 failed, 77 passed, 1 skipped.** Every failure is `TypeError` in node `classify_intent`. | Every chat request fails with `assistant_workflow_failed`. Module 1 chat does not work today. Phase 1 cannot be validated on a red baseline. |
| B2 | `backend/.env.example` contains values that look like a live OpenAI key and a real `SECRET_KEY`. | `.env.example` lines for `SECRET_KEY` and `OPENAI_API_KEY`. | Credential exposure risk. Rotate the key at the provider, replace both with placeholders, and use a new `SECRET_KEY` (rotating it signs everyone out). |
| B3 | The workspace is not a git repository. | `git rev-parse` fails. | There is no history to diff or roll back against while changing Module 1 files. Recommend `git init` plus a baseline commit (with `.env` ignored) before Phase 1. |

## 1. Existing reusable components (verified by reading the code)

| Area | Component | How Module 2 reuses it |
|---|---|---|
| Graph | `graphs/assistant_graph.py`: `StateGraph` with a `_tracked` wrapper that tags `failed_node`. `nodes.py`: `AssistantNodes` class. `state.py`: `AssistantState` TypedDict. `routing.py`: pure conditional edges. | Extend the same graph. Add nodes after `route_request`. `agent_handoff` is the documented plug-in point. |
| Intent | `schemas/intent.py`: `Intent`, `AgentName`, `INTENT_TO_AGENT`, `IntentResult` (entities are loose `name`/`value` strings). `validate_intent_result` derives agents from intents, so the LLM cannot choose agent names. | Keep. Planning must convert loose entities into typed tool inputs, validated deterministically. |
| Agents | `agents/registry.py`: `AGENT_REGISTRY: dict[Intent, AgentSpec]` with `available=False` for all but GENERAL. `intent_router.py`: `decide_route`, `build_handoffs`. | Evolve into the real registry (see C1). |
| Services | `AssistantService`: ownership check, user-message persistence, in-flight lock, `client_request_id` idempotency, failure recording, SSE events (`conversation`, `intent`, `token`, `done`, `error`). | Keep the persistence order. Add an `execution` event type and execution ids in `ChatResponse`. |
| Persistence | `Database` wrapper with explicit collections and `ensure_indexes`. Repositories take `db`. `MongoModel`/`PyObjectId`. Every query carries `user_id`. | Same pattern for the new collections. |
| Auth | `current_user` (cookie JWT, session check, CSRF on all unsafe methods), `rate_limit_by_user(name)`. | All new routers use these dependencies. |
| Errors | `AppError` subclasses with `status_code`/`code`/`message`, one JSON error shape, redaction util. | Add the typed Module 2 error family (section 17 of the brief) as `AppError` subclasses. |
| Tests | `FakeDatabase` / `FakeCollection` (supports `$set`, comparison ops, unique keys, fault injection), `ScriptedLLM`, `ApiClient` with auto CSRF, the same suite on real Mongo via `TEST_MONGODB_URL`. | Extend the fake with the new collections and operators (see section 4). |
| Frontend | Zustand stores, SSE client (`services/sse.ts`), `UiMessage`, `IntentAnalysis`, shadcn-style `ui/` components, vitest and Playwright. | Add an execution panel and confirmation card to the existing message components. |

## 2. Missing components

- Execution plan schema, action registry, planner and validator.
- Tool registry and executor (timeouts, retries, idempotency, typed errors).
- Permission and confirmation engine, including server-side pending confirmations.
- Specialist agents. All except GENERAL are placeholders today.
- Domain collections, repositories and services (tasks, reminders, transactions, budgets, learning, memories).
- Execution persistence (`execution_plans`, `executions`, `tool_execution_logs`, `pending_confirmations`).
- Integration/provider layer: connections, encrypted credentials, provider interfaces.
- Job queue and scheduler for recurring reminders and long-running work.
- Frontend execution UI and API types.
- LangSmith wiring (no tracing code exists; `langsmith` is not in `requirements.txt`).
- Execution evals separate from the intent evals.
- Settings: `agent_*_enabled` flags, `execution_*` limits, an encryption key for credentials, timezone default.

## 3. Architectural conflicts and decisions needed

**C1. `app/agents/registry.py` (module) versus the proposed `app/agents/registry/` (package).**
They cannot coexist under one import name. *Proposal:* convert to a package `agents/registry/` whose `__init__` re-exports `AGENT_REGISTRY` and `AgentSpec`, so `intent_router.py` and `build_handoffs` keep working unchanged.

**C2. Agent identifiers.** Module 1 uses `Intent.PLANNER` and `AgentName.PLANNER = "planner_agent"`, and the frontend mirrors both. The brief's examples use `"PLANNER"` keys. *Proposal:* keep Module 1's enums as the only identifiers. The brief's strings map to `Intent` values. No renames.

**C3. Loose entities.** `ExtractedEntity` is only `{name, value}` strings. Money, dates and recurrence need typed validation. *Proposal:* do not change `IntentResult`. Add a second structured LLM call at planning time ("interpret to an action registry entry") whose output is validated against per-action Pydantic input models. The LLM can only choose among registered actions.

**C4. `AssistantNodes` calls repositories directly** (users, messages, conversations). That is the existing convention. Rule 12 ("no database queries in nodes") is read as "no raw queries in nodes". *Proposal:* new nodes call **services only** (`ExecutionService`, `PlanningService`, `PermissionService`) and never repositories or collections.

**C5. In-flight lock is per process and per conversation.** A pending confirmation spans requests, so it needs a durable state in `pending_confirmations`, with an atomic compare-and-set status transition.

**C6. Single-process rate limiter** (documented limitation). Execution endpoints reuse it. Redis is only introduced in Phase 6, and only with documented config.

**C7. Fake Mongo is minimal.** Module 2 needs `find_one_and_update`, `update_many`, `$inc`, `$push`, `$set` on arrays, `$or`/`$and`, `$exists`, aggregation for reports, and unique-index emulation for the new collections. Extend `fake_mongo.py`, and run the new repository tests against real Mongo when `TEST_MONGODB_URL` is set. Reports will use simple find plus Python `Decimal` summing, or `$group` only if tested on real Mongo.

**C8. Money.** BSON has no decimal for PyMongo by default. *Proposal:* store `Decimal128` (or integer minor units plus `currency`), parse through `Decimal`, and never use floats.

**C9. Streaming events.** `AssistantService.run` forwards only `custom` events and the final state. Adding `execution` and `confirmation` events is additive. Existing frontend event handlers ignore unknown events, which still needs to be confirmed in `sse.ts` before Phase 5.

**C10. `frontend/AGENTS.md` warns that this Next.js version has breaking changes.** Before any frontend work (Phase 5), read the relevant guides under `frontend/node_modules/next/dist/docs/`.

## 4. Target architecture

```
Next.js ──rewrite──> FastAPI ──> Auth/CSRF ──> AssistantService
                                                   │
                                           LangGraph (extended)
 load_user_context → load_history → classify_intent → validate_intent → check_clarification
        clarification ─────────────────────────────────────────────────────────────┐
        otherwise → route_request ─ general → general_path ───────────────┐        │
                         └ specialist → build_plan → validate_plan        │        │
                                         → authorize ─ needs confirm → request_confirmation ─┐
                                                     └ ok → execute_plan → verify_results    │
                                                            → persist_execution              │
                                              generate_response ◄────────────────────────────┘
                                                   → save_response → END
 Resume path: POST /executions/{id}/confirm → revalidate → authorize → execute_plan → …
```

Layers (each depends only on the one below):
`api/v1/*` → `services/*` (PlanningService, PermissionService, ExecutionService, domain services) → `tools/*` and `agents/*` (deterministic tool executors; agents choose and parameterise registered actions) → `repositories/*` → `core/database`.

Key design points:
- **Intent ≠ authorization.** `PermissionService` is the only component that can mark a step `AUTHORIZED`. The tool executor refuses any step without a server-side authorization record.
- **Confirmation** binds to a SHA-256 hash of the canonical (user, plan, steps, inputs). It has a TTL and a single-use atomic transition `PENDING → CONFIRMED`. Any plan change invalidates it. Plain follow-up text never counts as approval. Only the confirm endpoint does.
- **Idempotency:** `(user_id, execution_id, step_id)` is the unique key on `tool_execution_logs`. Non-idempotent external tools are never auto-retried.
- **Agents:** one shared `SpecialistAgent` interface plus an `AgentConfig` (responsibility, allowed actions, instructions, permissions). No per-agent orchestration.

## 5. Proposed folder structure (additions only)

```
backend/app/
  agents/
    registry/{__init__,agent_registry,agent_config,agent_types}.py   # replaces registry.py (C1)
    base.py                      # SpecialistAgent interface
    supervisor/execution_router.py
    planner/ finance/ learning/ memory/ …   # Phase 2+
  tools/
    registry/{tool_registry,tool_config,tool_schema}.py
    executor.py                  # validate → authorize → timeout → retry → log
    planner/ finance/ learning/ memory/ …   # Phase 2+
  schemas/execution.py           # ExecutionPlan, ExecutionStep, statuses, API DTOs
  models/{execution,task,reminder,transaction,budget,learning,memory,integration}.py
  repositories/{execution,confirmation,task,…}_repository.py
  services/{planning,permission,execution}_service.py  (+ domain services)
  graphs/{nodes.py (extend), execution_nodes.py, routing.py (extend), state.py (extend)}
  api/v1/executions.py  (+ tasks, finance, … per phase)
backend/tests/{unit,integration,api}/…   # + fakes extended
backend/evals/execution_dataset.json, run_execution_eval.py   # separate from intent evals
```

## 6. Database design – Phase 1 collections

| Collection | Key fields | Indexes |
|---|---|---|
| `execution_plans` | `_id`, `user_id`, `conversation_id`, `user_message_id`, `plan` (validated), `plan_hash`, `created_at` | `(user_id, created_at desc)`, `(user_id, user_message_id)` unique |
| `executions` | `_id`, `user_id`, `conversation_id`, `user_message_id`, `plan_id`, `status`, `steps[{step_id, agent, action, status, result, error}]`, `error`, `started_at`, `completed_at`, `version` (optimistic concurrency) | `(user_id, created_at desc)`, `(user_id, conversation_id)` |
| `tool_execution_logs` | `user_id`, `execution_id`, `step_id`, `tool_name`, `status`, `attempt`, `latency_ms`, `redacted_input_digest`, `error_code` | unique `(user_id, execution_id, step_id)`; TTL (retention, configurable) |
| `pending_confirmations` | `user_id`, `execution_id`, `plan_hash`, `status` (pending/confirmed/cancelled/expired), `expires_at`, `confirmed_at` | `(user_id, execution_id)` unique; TTL on `expires_at` plus 7 days |

Phase 2 adds `tasks`, `reminders`, `financial_transactions`, `budgets`, `learning_goals`, `learning_progress` and `memories`. Phase 3 adds `integration_connections` and `external_events`. All are user-scoped, with timestamps and ownership-scoped repository methods.

## 7. API, dependencies, configuration, risks

- **API (Phase 1):** `GET /api/v1/executions`, `GET /api/v1/executions/{id}`, `POST …/{id}/confirm`, `POST …/{id}/cancel`. `POST /executions` is deferred: chat is the entry point, and a second entry point would duplicate idempotency.
- **Dependencies:** none for Phase 1. Later: `cryptography` (credential encryption, Phase 3), `langsmith` (Phase 6), a job library plus Redis (Phase 6, to be decided with you).
- **New settings:** `agents_enabled` (comma list), `execution_confirmation_ttl_seconds`, `tool_default_timeout_seconds`, `tool_max_retries`, `credential_encryption_key` (Phase 3), `default_timezone`.
- **Risks:** B1–B3; fake-Mongo fidelity (C7); LLM plan quality (mitigated by an action allowlist, typed validation and execution evals); Module 1 SSE and frontend contracts (C9); no real Mongo or LLM available in this environment to validate against.

## 8. Phase plan (the brief's phases, with Phase 1 scoped)

**Phase 1 – Execution foundation (next):** agent registry package, tool registry and executor, `ExecutionPlan`/`ExecutionStep` schemas, status state machine, permission and confirmation engine, execution/confirmation/log repositories and indexes, typed errors, `executions` read/confirm/cancel API, graph nodes for plan → authorize → execute → verify → persist (with GENERAL staying on the existing path), and unit, integration and API tests. A small internal test-only tool set is used to exercise the framework. It is never registered in production.
Phases 2–6 follow the brief's order. A Phase 2 checkpoint will be requested before building Planner, Finance, Learning and Memory.

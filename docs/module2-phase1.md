# Module 2 – Phase 1: Execution Foundation

Status: implemented and tested. **No production specialist tools are registered yet** (Phase 2), so user-visible behaviour
is unchanged: specialist requests still take the Module 1 hand-off path until an agent has at least one registered tool.

## What exists

| Piece | Where | Purpose |
|---|---|---|
| Agent registry | `app/agents/registry/` (package; re-exports Module 1 `AGENT_REGISTRY`, `AgentSpec`) | Config for all 9 agents, live "executable" check (enabled + has tools), typed errors for unknown/disabled agents |
| Tool registry | `app/tools/registry/` | Tool contract (`ToolSpec`: schemas, category, timeout, retry, idempotency, provider), action→tool lookup, LLM-facing catalog |
| Tool executor | `app/tools/executor.py` | Re-validate input → claim step → provider check → timeout/retry → validate output → log |
| Plan schemas | `app/schemas/execution.py` | `PlanDraft` (untrusted LLM output) → `ExecutionPlan` (validated) → `ExecutionOut` (API) |
| Planning | `app/services/planning_service.py` | LLM proposes; backend validates agents, actions, typed inputs, dependencies, risk |
| Permissions | `app/services/permission_service.py` | Categories A/B/C, explicit-request rule, confirmation, re-check before every step |
| Execution lifecycle | `app/services/execution_service.py` | register → authorize → confirm → run → verify → finalize; deterministic reply text |
| Persistence | `app/repositories/{execution,confirmation,tool_log}_repository.py` | `execution_plans`, `executions`, `pending_confirmations`, `tool_execution_logs` |
| Graph | `app/graphs/execution_nodes.py`, `assistant_graph.py`, `routing.py` | Extends the existing graph; no repository access in nodes |
| API | `app/api/v1/executions.py` | list / get / confirm / cancel |

## Workflow

```
route_request ─ general ──────────────► general_path ─► generate_response
              └ handoff ─ no executable agent ─► agent_handoff (Module 1, unchanged) ─► generate_response
                        └ executable ─► build_plan ─► validate_plan ─► authorize_plan
                              ├ needs approval ─► request_confirmation ─────────────┐
                              └ authorized ─► execute_plan ─► verify_results ─► persist_execution
                         (any planning/authorization failure) ─────────────────────► compose_execution_response ─► save_response
```

Replies for execution outcomes are rendered **deterministically from persisted, verified step results**, never by the LLM,
so a reply cannot claim a success the database does not show.

## Safety rules enforced in code (and covered by tests)

* The LLM can only choose among registered `(agent, action)` pairs; agent names come from the `Intent` enum; unknown fields are dropped; a step for an agent the user's request did not involve is rejected (never rerouted).
* Intent ≠ authorization. Writes (B/C) require `requires_action`; reads do not. Category C always needs confirmation.
* Confirmation is bound to `sha256(user, request, every step's action/tool/input/dependencies)`. The client must echo the `plan_hash`; any change invalidates it; it is single-use (atomic compare-and-set), expires (default 15 min), and a chat message such as "yes" is never approval.
* Authorization is re-checked immediately before each step (user active, plan unmodified, agent/tool enabled, confirmation present).
* A step body runs at most once: unique `(user, execution, step)` claim; a duplicate gets the stored result; an unfinished claim is reported as outcome-unknown, never re-run. Non-idempotent tools are never auto-retried.
* Tool errors are typed; unexpected exceptions are replaced by a generic message; raw inputs are never logged (digest only); `redact()` is applied to stored error text.
* Every query is scoped by the authenticated `user_id`; other users' executions return `404 execution_not_found`.
* Dependent steps are `SKIPPED` when a dependency fails; independent steps still run; the final state is `COMPLETED` only if every step succeeded and its stored output re-validates.

## Execution states

`PENDING → PLANNING → AWAITING_CONFIRMATION | AUTHORIZED → RUNNING → COMPLETED | PARTIALLY_COMPLETED | FAILED`, plus `CANCELLED` and `EXPIRED`.
Illegal moves are rejected in `ALLOWED_TRANSITIONS` (`app/schemas/execution.py`).

## API (all under `/api/v1`, cookie auth, CSRF on writes)

| Method | Path | Notes |
|---|---|---|
| GET | `/executions?page&page_size&conversation_id&status` | Own executions, newest first |
| GET | `/executions/{id}` | Expires a stale confirmation on read |
| POST | `/executions/{id}/confirm` | Body `{"plan_hash": "<64 hex>"}`; runs the plan once; idempotent |
| POST | `/executions/{id}/cancel` | Only before the plan starts running |

Chat responses gain `execution` (`ExecutionOut` or `null`) and new `execution_status` values:
`awaiting_confirmation`, `executed`, `partially_executed`, `execution_failed`, `execution_cancelled`, `execution_pending`.
SSE gains an `execution` event (before `token`/`done`). Error codes are lowercase (`unsupported_action`, `confirmation_expired`, ...), matching Module 1.

## Configuration (all optional; see `backend/.env.example`)

`EXECUTION_ENABLED`, `DISABLED_AGENTS` (comma list of intents), `EXECUTION_CONFIRMATION_TTL_SECONDS` (900),
`EXECUTION_MAX_STEPS` (8), `TOOL_DEFAULT_TIMEOUT_SECONDS` (15), `TOOL_MAX_RETRIES` (2), `TOOL_RETRY_BACKOFF_SECONDS` (0.5),
`RATE_LIMIT_EXECUTION_PER_MINUTE` (30). No new infrastructure dependency was added.

## Retention

`tool_execution_logs`: TTL 90 days. `pending_confirmations`: removed 7 days after expiry. `executions` / `execution_plans`: kept (history).

## Known limitations (Phase 1)

* No production tools: planner/finance/learning/memory arrive in Phase 2. Tests use TEST-ONLY tools (`tests/fakes/fake_tools.py`).
* Steps run sequentially; parallel independent execution is Phase 4.
* An execution interrupted by a process crash stays `RUNNING` until a Phase 6 sweeper exists. An exception inside a run marks it `FAILED`.
* Static Module 1 `AGENT_REGISTRY[...].available` is unchanged; Phase 2 should make hand-off metadata use `AgentRegistry.is_executable`.
* User timezone defaults to UTC (no timezone preference stored yet).
* Chat replies for execution outcomes are not LLM-polished by design (accuracy over fluency).
* LangSmith tracing, background jobs, load tests: Phase 6. Frontend UI for confirmation/history: Phase 5 (types are already in `frontend/types/index.ts`).
* Verified only against the in-memory Mongo fake and a scripted LLM. The real-MongoDB index test (`TEST_MONGODB_URL`) and a live-LLM planning run have **not** been executed. Real planner output via structured outputs needs a live run before relying on it.

# LifeOS AI – Module 1 architecture

## Request flow

```
Browser ──(same-origin /api/v1/*, Next.js rewrite)──▶ FastAPI
  auth cookies + CSRF check ─▶ ownership check ─▶ save user message
  ─▶ LangGraph workflow ─▶ save assistant message ─▶ structured JSON (or SSE stream)
```

The browser never talks to the LLM provider and never sees API keys. Calls go through a Next.js rewrite so
cookies are first-party (no CORS in the default setup; CORS is still locked to `FRONTEND_ORIGIN`).

## Backend layers (`backend/app`)

| Layer | Responsibility | Never does |
|---|---|---|
| `api/v1/*` | HTTP shape, validation, wiring | LLM calls, Mongo queries |
| `services/` | business rules (auth, conversations, assistant orchestration, context, titles) | HTTP concerns |
| `repositories/` | all MongoDB access, every query scoped by `user_id` | business rules |
| `graphs/` + `agents/` | LangGraph state/nodes/routing; classifier, router, response generator | persistence details (uses repositories) |
| `services/llm_service.py` | provider abstraction (OpenAI / Gemini), timeouts, error mapping | – |
| `dependencies/` | composition root (`Container`) and request dependencies (auth, CSRF, rate limits) | – |
| `core/` | settings, security primitives, errors, logging, DB | – |

The app is built by `create_app(settings, db=None, llm=None)`; tests inject a fake DB and fake LLM.

## LangGraph workflow

```
START → load_user_context → load_history → classify_intent → validate_intent → check_clarification
          check_clarification ─ requires_clarification ─▶ generate_clarification ──────────────▶ save_response
          check_clarification ─ otherwise ─▶ route_request ─ general ─▶ general_path ─┐
                                                           └ handoff ─▶ agent_handoff ─┴▶ generate_response ▶ save_response ▶ END
```

* **State** (`graphs/state.py`) is a TypedDict; each node returns a partial update.
* **validate_intent** makes the model output consistent: agent names are *derived* from the validated intents, so the
  LLM can never invent an agent; a low-confidence guess about a specialist request becomes a clarification.
* **Nodes emit UI events** (`intent`, `token`) through LangGraph's custom stream writer. `POST /assistant/chat` and
  `POST /assistant/chat/stream` use the exact same graph; the former simply ignores the events.
* **Hand-off only.** Specialist agents are *not executed*. `agent_handoff` builds metadata (agent, intent, entities,
  `available: false`) from `agents/registry.py`, and the response prompt forbids claiming any action was performed.
* **Adding an agent (Module 2+):** add the `Intent`/`AgentName` enum values and the `INTENT_TO_AGENT` entry
  (`schemas/intent.py`), a registry entry (`agents/registry.py`), and an executor inside `agent_handoff`.

## Persistence order and failure handling

1. verify ownership (or create the conversation, placeholder title = first message) →
2. save the user message (`status=pending`) → 3. run the graph →
4. `save_response` stores the assistant message **only after generation succeeded** (user message → `completed`).

On failure the user message is kept and marked `failed`; a debugging record goes to the separate
`execution_failures` collection (error code, exception type, failing node, secret-redacted detail). The client receives
a typed error (never a trace). `client_request_id` makes retries idempotent: a retry reuses the saved user message, and
replaying an already answered request returns the stored answer without calling the LLM again. A per-conversation
in-process lock rejects concurrent duplicates with `409 request_in_progress`.

## Context management (short-term only)

`ContextService`: newest-first window of the last **20** messages under a **3000-token** budget (estimate: ~4 chars per
token, intentionally approximate; the latest message is always kept). Older messages are compressed into a **rolling summary**
cached on the conversation (`summary`, `summary_up_to`) and sent as part of the system prompt; summarization is best-effort
and never blocks a reply. This is *not* long-term memory (Module "Memory Agent").

## Conversation titles

Placeholder title (first 60 chars) is saved instantly; an asyncio task asks the LLM for a short title after the reply has
been returned and updates it only while `title_source == "placeholder"` – a manual rename is never overwritten.

## Authentication & sessions

* Passwords: Argon2id (argon2-cffi), hashed in a worker thread; constant-ish login timing for unknown emails.
* **Access token**: JWT (HS256, 15 min) in an `HttpOnly; SameSite=Lax` cookie (`Secure` via `COOKIE_SECURE`).
* **Refresh token**: random 48-byte value in an `HttpOnly` cookie scoped to `/api/v1/auth`; stored only as a SHA-256 hash in
  the `sessions` collection, **rotated on every refresh** (the previous token stops working). Logout revokes the session
  server-side, so a replayed access cookie is rejected too (`sid` is checked on every request).
* "Remember me" → persistent cookies and a 30-day refresh session; otherwise browser-session cookies and a 12 h server expiry.
* **CSRF**: double-submit token. `csrf_token` cookie (readable by JS) must equal the `X-CSRF-Token` header on every
  POST/PATCH/PUT/DELETE except `login`/`register`. Requests with no session get a plain `401` first.
* `logged_in=1` is a non-sensitive hint cookie used only by Next.js middleware to redirect; the backend is the enforcement point.
* The caller's identity comes only from the signed cookie. A `user_id` in a body/query is ignored.

## Security controls

Ownership-scoped queries everywhere (404 for both "missing" and "someone else's"), ObjectId validation at the boundary,
escaped search (no regex injection), request-size limit (64 KB), per-user / per-IP / per-email rate limits, CORS allow-list,
security headers, centralized error shape without stack traces, audit log lines (`lifeos.audit`) for register/login/failed
login/delete/assistant failures, secret redaction before failures are stored, `SecretStr` for provider keys, user content and
history are wrapped as data in prompts with explicit "untrusted input" rules, API docs disabled in production.

## MongoDB

| Collection | Fields | Indexes |
|---|---|---|
| `users` | `_id, full_name, email (normalized), password_hash, is_active, is_verified, preferences{theme,show_confidence,expand_analysis}, created_at, updated_at` | `uniq_email` (unique) |
| `conversations` | `_id, user_id, title, title_source, status, created_at, updated_at, last_message_at, last_message_preview, summary, summary_up_to` | `user_updated (user_id, updated_at↓)`, `user_status_updated (user_id, status, updated_at↓)` |
| `messages` | `_id, conversation_id, user_id, role, content, intent, intent_reason, target_agents, metadata, created_at, client_request_id, status, reply_to` | `conv_created (conversation_id, created_at)`, `user_created (user_id, created_at↓)`, `uniq_client_request (conversation_id, client_request_id)` unique **partial** |
| `sessions` *(added)* | `_id, user_id, token_hash, remember, user_agent, created_at, last_used_at, expires_at, revoked_at` | `uniq_token_hash` (unique), `session_user`, `ttl_expires` (TTL) |
| `execution_failures` *(added)* | `_id, user_id, conversation_id, user_message_id, error_code, error_type, detail, node, created_at` | `user_created (user_id, created_at↓)` |

All references are stored as `ObjectId`. Messages are ordered/paginated by `_id` (monotonic) with a `before` cursor.

## Design decisions worth knowing

* **PyMongo native async** (`AsyncMongoClient`) instead of Motor (deprecated). No ODM: small Pydantic document models + repositories.
* **`function_calling`** structured output for OpenAI to avoid strict-JSON-schema restrictions on free-form fields.
* `extracted_entities` is a list of `{name, value}` pairs rather than a free-form dict (schema-safe for every provider).
* In-memory rate limiter and in-flight lock are per process; use Redis for multi-instance deployments.
* The app boots without an LLM key (auth etc. work); AI endpoints then return `503 llm_not_configured`.

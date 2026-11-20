# API reference (`/api/v1`)

Interactive docs (development only): `http://localhost:8000/docs`.

**Auth model:** HttpOnly cookies set by the server. Mutating requests (POST/PATCH/PUT/DELETE) except `auth/login` and
`auth/register` must send `X-CSRF-Token: <value of the csrf_token cookie>`.

**Error shape (all non-2xx):**
```json
{"error": {"code": "validation_error", "message": "Password must include a symbol",
           "request_id": "…", "details": [{"field": "password", "message": "…"}]}}
```
Codes: `validation_error 422`, `invalid_id 422`, `unauthorized 401`, `token_expired 401`, `invalid_credentials 401`,
`account_disabled 403`, `csrf_failed 403`, `conversation_not_found 404`, `email_exists 409`, `request_in_progress 409`,
`payload_too_large 413`, `rate_limited 429 (Retry-After)`, `llm_provider_error 502`, `invalid_llm_output 502`,
`llm_timeout 504`, `llm_not_configured 503`, `database_unavailable 503`, `assistant_workflow_failed 500`, `internal_error 500`.

## Authentication
| Method & path | Body | Result |
|---|---|---|
| `POST /auth/register` | `{full_name, email, password, confirm_password}` | `201 {user}` + cookies |
| `POST /auth/login` | `{email, password, remember_me}` | `{user}` + cookies |
| `POST /auth/refresh` | – (refresh cookie + CSRF header) | `{user}` + rotated cookies |
| `POST /auth/logout` | – | `204`, cookies cleared, session revoked |
| `GET /auth/me` | – | `User` |

Password rules: ≥10 chars, upper + lower case, a digit, a symbol, ≤128, not common, must not contain the email name.
`User = {id, full_name, email, is_active, is_verified, preferences{theme, show_confidence, expand_analysis}}`

## Users
`GET /users/me` · `PATCH /users/me {full_name?, preferences?{theme?, show_confidence?, expand_analysis?}}`

## Conversations
| | |
|---|---|
| `POST /conversations {title?}` | `201 Conversation` |
| `GET /conversations?page=1&page_size=30&status=active\|archived&q=` | `{items, total, page, page_size, has_more}` newest activity first; `q` = literal title search |
| `GET /conversations/{id}` | `Conversation` |
| `PATCH /conversations/{id} {title?, status?}` | `Conversation` (rename / archive) |
| `DELETE /conversations/{id}` | `204` (also deletes its messages) |
| `GET /conversations/{id}/messages?limit=50&before=<cursor>` | `{items (oldest first), has_more, next_cursor}` |

`Conversation = {id, title, status, created_at, updated_at, last_message_at, last_message_preview}`
`Message = {id, conversation_id, role, content, intent, intent_reason, target_agents, status, metadata, created_at}`

## Assistant
### `POST /assistant/chat`
Request: `{conversation_id?: string, content: string(1–8000), client_request_id?: string(8–64, [A-Za-z0-9_-])}`
```json
{
  "conversation_id": "…", "message_id": "…", "user_message_id": "…",
  "response": "I can help you organize a two-hour Python session for tomorrow.",
  "primary_intent": "LEARNING", "intents": ["LEARNING", "PLANNER"],
  "target_agents": ["learning_agent", "planner_agent"],
  "intent_reason": "The user wants to study Python and allocate two hours for it.",
  "confidence": 0.95, "requires_action": true,
  "requires_clarification": false, "clarification_question": null,
  "extracted_entities": [{"name": "topic", "value": "Python"}, {"name": "duration", "value": "two hours"}],
  "execution_status": "handoff_prepared", "created_at": "2026-01-01T10:00:00Z"
}
```
`execution_status`: `completed` (answered directly), `handoff_prepared` (specialist metadata prepared, nothing executed),
`clarification_needed`. `confidence` is a model-estimated signal, **not** a calibrated probability.

### `POST /assistant/chat/stream`  (`text/event-stream`)
Same request. Frames: `conversation {conversation_id, user_message_id}` → `intent {primary_intent, intents, target_agents,
intent_reason, confidence, requires_clarification, clarification_question, requires_action, extracted_entities}` →
`token {text}`* → `done <ChatResponse>`; on failure `error {code, message}` (the user message is kept).
Ownership/validation errors are returned as normal HTTP errors before the stream starts.

### `POST /assistant/classify-intent`
`{content, conversation_id?}` → `IntentResult` (no persistence, rate limited).

### `GET /assistant/health`
`{status: "ok"|"degraded", llm_configured, llm_provider}` – public; never exposes secrets. `GET /health` (root) pings MongoDB.

Rate limits (per minute, configurable): chat 20 and classify 20 per user; login 10 per IP and per email; register 5 per IP.

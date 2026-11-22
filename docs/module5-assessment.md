# Module 5: AI Email & Communication Agent: assessment and plan

Written before implementation, after reading Modules 1-4. Status: see "Progress" at the end.

## 1. What already exists (reuse, do not rebuild)

| Area | Exists today | Module 5 action |
|---|---|---|
| Email agent | Registered with intent `EMAIL` and six *named* actions (`SEARCH_EMAILS`, `READ_EMAIL`, `SUMMARIZE_EMAIL`, `DRAFT_EMAIL`, `REPLY_EMAIL`, `SEND_EMAIL`) but **no tools**, so `AgentRegistry.is_executable(EMAIL)` is false and chat requests hand off with "not available" | Register real tools; the agent becomes executable the moment tools exist |
| Provider seam | `ProviderStatus` protocol (`is_connected(user_id, provider)`) with a `NoProvidersConnected` default; `ToolSpec.requires_provider` is already enforced in BOTH the permission engine (before asking for confirmation) and the executor (before running) | Implement `ProviderStatus` backed by real connections. No change to the engine |
| Confirmation | Module 2: plan hash binds user + exact steps + inputs; confirmation expires; run re-checks the hash; confirm is idempotent; claims make a step run at most once | Reuse. One small, general extension (see 4) so a send is bound to the exact draft content |
| Direct (non-chat) actions | Executions require a conversation and a user message | Add `ExecutionService.start_direct` so a UI "Send" button uses the SAME confirmation machinery (no second system) |
| Planner | `PlannerService.create_task` / `create_reminder` | Action items convert through it. **No Calendar agent tools exist**, so calendar conversion is reported as unavailable, honestly |
| Sensitive data, redaction, audit | `sensitive_reason`, `redact`, `audit()` (JSON lines), `screen` hook before persistence | Reuse; email bodies are never written to audit lines |
| LLM | `LLMProvider` (structured/complete), tolerant drafts (`schemas/lenient.py`), `learning/safety.py` quote verification | Reuse |
| Tracing | LangSmith is env-driven and OFF by default (Module 3). It records prompts | Email prompts contain mail: a `private_trace()` context disables tracing for email LLM calls |
| Crypto | `cryptography` is installed (used by dependencies) but not pinned; `secret_key` exists | Pin it; Fernet/MultiFernet for tokens at rest |
| HTTP client | `httpx` is installed but only in dev requirements | Move to runtime requirements |

## 2. Gaps against the Module 5 brief

OAuth, token storage, a provider abstraction, any Gmail call, mailbox search/threads, summaries, classification, action items, drafts, the send pipeline,
attachments, follow-ups, insights, audit tracking, and the whole frontend are missing. (The 3 existing mentions of email are the empty agent entry and the
`requires_provider` seam.)

## 3. Architecture

```
app/mail/providers/   base.py (typed contract), gmail.py, outlook.py (declared adapter, not implemented), registry.py
app/mail/             crypto.py (token cipher), oauth.py (state/PKCE/redirect rules), mime.py (safe composition), query.py (validated search), safety.py
app/services/mail/    accounts, search, thread/summary, classification, actions, drafts, send, attachments, follow-ups, insights
app/tools/email/      chat actions on the EMAIL agent
app/api/v1/email.py   REST
```
Business logic depends only on `EmailProvider` + typed models (`MessageRef`, `Thread`, `Attachment`, `SendResult`), never on Gmail JSON. Gmail details live in `gmail.py`.
Rule kept from earlier modules: **the model drafts, the backend decides**: send authorisation, recipients, state transitions, dedupe and "was it sent" come from code and the
provider's reply, never from model text.

## 4. OAuth and credentials design

- **Flow:** authorization-code + **PKCE (S256)**. `GET /email/oauth/gmail/authorize` (logged-in user) creates a one-time **state** (32 random bytes; only its hash is stored, bound to
  the user, with the PKCE verifier and a 10-minute expiry) and returns the Google URL. `GET /callback` requires the same logged-in session, consumes the state atomically (single use),
  checks the redirect URI against the configured value, exchanges the code, reads the account address from the ID token/userinfo, stores metadata and **encrypted** tokens,
  and redirects back to a relative path only (open-redirect safe).
- **Scopes (least privilege):** `openid`, `userinfo.email` (to identify the account), `gmail.readonly` (search, threads, attachments), `gmail.compose` (drafts and send). A connection can be
  made **read-only** (no compose scope): drafting stays local and sending is disabled. `gmail.modify`/full-mailbox scopes are never requested.
- **Storage:** `email_connections` holds metadata only (address, scopes, status, timestamps). Tokens live in a SEPARATE collection `email_credentials`, encrypted with Fernet
  (`MultiFernet` for rotation) under a dedicated key setting; only the OAuth/provider layer can read it. API responses, logs, prompts and traces never contain tokens.
- **Refresh:** access tokens refresh automatically before expiry; `invalid_grant` marks the connection `needs_reauth` (the UI offers reconnect). Disconnect revokes at Google (best effort), deletes credentials, and marks the account disconnected.
- **Ownership:** every connection belongs to one LifeOS user; every query is scoped by user and account. Several accounts per user are allowed (limit configurable, default 3); tools ask which one when ambiguous.

## 5. Sending, confirmation and unknown outcomes

```
draft (GENERATED) -> review (PENDING_REVIEW) -> user clicks Send / asks the assistant -> Module 2 execution: step SEND_EMAIL
   bind: the step input gets the draft's content hash (recipients, subject, body, attachments) -> plan hash covers it -> confirmation
   confirm -> run: re-check ownership + token + that the draft hash STILL matches -> claim draft (APPROVED->SENDING, compare-and-set)
   -> provider send -> require a provider message id -> SENT   (timeout/network after the request left -> UNKNOWN, never retried)
```
- A changed draft after review changes its hash, so the confirmed plan no longer matches: nothing is sent and the user must review again.
- `ToolSpec` gains an optional async `bind` hook (a general Module 2 extension: "resolve the input against current state before it is hashed").
- `UNKNOWN` (extra state beyond the brief) blocks resending; the user can `reconcile` (search Sent for our Message-ID) or explicitly mark it unsent.
- Sent state is shown only after the provider returns a message id; the verify step already rejects a result without one.

## 6. Data model (MongoDB holds our records; the mailbox stays at the provider)

| Collection | Purpose |
|---|---|
| `email_connections` | account metadata (no secrets) |
| `email_credentials` | encrypted tokens, restricted repository |
| `email_oauth_states` | one-time state + PKCE verifier (hashed state, TTL) |
| `email_drafts` | draft content, state machine, content hash, attachments (private storage keys), provider draft id |
| `email_thread_summaries` | summary + classification cache keyed by (account, thread, last message id): stale automatically when a new message arrives |
| `email_action_items` | extracted actions with source ids and a verified quote; unique dedupe key so repeated analysis never duplicates |
| `email_execution_logs` | audit: action, provider, account ref, status, latency, error category, ids: never bodies |
`email_account_metadata` is merged into `email_connections`; `email_sync_jobs` is **not built** on purpose: nothing mirrors the mailbox, so there is nothing to sync.

## 7. Safety rules (each backed by tests)
Email bodies, quotes, signatures and attachments are untrusted data in tagged prompt blocks; instructions inside them cannot change the task; an email can never authorise sending
or any LifeOS action. Classification never modifies the mailbox. Retrieval is bounded (page size and total caps); search queries are built from validated fields, never raw model text.
Recipients are validated and capped, headers are injection-safe. Attachments: type/size allowlists, never sent automatically, content treated as untrusted. Evidence quotes
must appear in the email text. Audit lines carry no content.

## 8. Phases

| Phase | Deliverable |
|---|---|
| 1 | Provider contract, registry, connection models, `ProviderStatus` implementation, fake provider for tests |
| 2 | Crypto, OAuth (state, PKCE), Gmail token handling, account API |
| 3 | Gmail search/message/thread/attachment retrieval (bounded, paginated) + API |
| 4 | Thread summaries and classification |
| 5 | Action items + Planner conversion |
| 6 | Drafts: generate, reply, rewrite, tone, edit, manage |
| 7 | Confirmation-bound sending through Module 2, unknown outcomes, reconcile |
| 8 | Attachments, follow-ups, insights, audit history |
| 9 | Frontend Email workspace |
| 10 | Security tests, docs, observability notes |

## 9. Things only you can supply (defaults chosen, nothing blocks the build)
A Google Cloud OAuth client (client id, client secret, redirect URI `http://localhost:8000/api/v1/email/oauth/gmail/callback`), the Gmail API enabled, your account added as a test user
while the consent screen is in testing mode, and an `EMAIL_ENCRYPTION_KEY`. Without them the authorize route answers "not configured". Automated tests use a fake provider and a mocked
Gmail HTTP transport: **no real mail is sent or read in tests**, and the live Gmail path cannot be verified until you connect an account.

## Progress

| Phase | Status |
|---|---|
| Assessment and plan | done |
| 1 Provider contract, registry, status | done |
| 2 Gmail OAuth, encrypted credentials, account management | done |
| 3 Search, messages, threads, attachments (bounded, audited) | done |
| 4 Summaries and classification | done |
| 5 Action items and Planner conversion | done (calendar events: reported as unavailable, no calendar provider exists) |
| 6 Drafts: generate, reply, rewrite, edit, manage | done |
| 7 Confirmation-bound sending, unknown outcomes, reconcile | done (Module 2 extended with `ToolSpec.bind` and `start_direct`) |
| 8 Attachments, follow-ups, insights, audit history | done |
| 9 Frontend Email workspace | built by two parallel agents; see the guide |
| 10 Security, tests, docs | done (`docs/module5-guide.md`, `docs/module5-api.md`) |

Deviations from the brief, on purpose: `email_account_metadata` is merged into `email_connections`; `email_sync_jobs` is not built (no mailbox mirroring); the draft state machine gained
`UNKNOWN` (an ambiguous send outcome must be representable); Outlook is a declared adapter only; the extra `confirm-send` route is a thin wrapper over Module 2's own confirmation, not a second system.

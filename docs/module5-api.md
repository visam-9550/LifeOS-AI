# Module 5 API reference (Email)

Everything is under `/api/v1/email`, needs a logged-in session and (for writes) the CSRF header. The frontend `apiJson` helper in `frontend/services/api-client.ts`
handles both and supports `FormData`. Errors are `{ "error": { "code", "message", "request_id", "details" } }`.
Authoritative shapes are the Pydantic files named below (`backend/app/schemas/`). Mirror them in TypeScript.

**Rules the UI must respect**
- Mail text (`body_text`, `snippet`, quotes) is UNTRUSTED. Render as plain text, never as HTML. Show `signals` (possible-risk indicators) and attachment `warning`s.
- Nothing is "sent" until the server says so: only `draft.status === "SENT"` (with a `provider_message_id`) means sent. `UNKNOWN` means it MAY have been sent and was NOT retried.
- Sending is a two-step Module 2 confirmation: `POST /drafts/{id}/send` (sends nothing, returns an execution awaiting confirmation + `plan_hash`) then `POST /drafts/{id}/confirm-send`.
- Any edit to a draft changes its `content_hash`/`version` and invalidates an earlier confirmation.
- Routes marked **provider** call the mail provider (can be slow, can fail with 502/409/429); routes marked **LLM** call the model. Show spinners and retry.
- Typical error codes to handle: `provider_not_connected` (409), `email_reauth_required` (409: offer Reconnect), `email_scope_missing` (403), `email_provider_unavailable` (502), `email_provider_rate_limited` (429),
  `email_account_unusable` (422: pick an account), `email_draft_state` (409), `email_send_outcome_unknown`, `confirmation_expired`, `document_rejected`.

## Accounts and OAuth (`mail.py`)
| Method | Path | Notes |
|---|---|---|
| GET | `/accounts` | `{items: AccountOut[], configured, providers, max_accounts}`. `configured=false` means the server has no Google client: show a setup note |
| GET | `/oauth/gmail/authorize?access=read\|read_write&return_to=/email` | returns `{authorization_url}`: navigate the browser to it. `read` connects without permission to draft or send |
| (browser) | `/oauth/gmail/callback` | Google redirects here, then the app is redirected to `/email?connected=1` or `/email?error=<code>` (codes: `session_expired`, `access_denied`, `incomplete`, `email_oauth_invalid_state`, `email_scope_missing`, `email_account_unusable`, ...) |
| DELETE | `/accounts/{id}` | disconnect (revokes at Google, deletes stored tokens) |
`AccountOut`: `status` active\|needs_reauth, `access` read\|read_write, `capabilities`, `needs_reauth` (offer Reconnect = run authorize again).

## Search, messages, threads (`mail_read.py`) **provider**
`GET /search` params: `q, sender, recipient, subject, after, before (YYYY-MM-DD), unread, starred, has_attachment, folder (inbox|sent|drafts|anywhere), page_size (<=50), page_token, account_id`
-> `{account, items: MessageSummaryOut[], next_page_token, estimated_total, query}`. One page per call.
`GET /messages/{id}` -> `MessageOut` (`body_text`, `attachments[]`, `signals[]`, `untrusted_content`). `GET /threads/{id}` -> `ThreadOut` (messages oldest first, `truncated`).
`GET /messages/{id}/attachments`, `GET /messages/{id}/attachments/{aid}/text`, `POST /messages/{id}/attachments/{aid}/summarize` (**LLM**) -> `mail_extras.py`: only plain-text types are readable.

## Understanding mail (`mail_analysis.py`) **provider + LLM**
- `POST /threads/{id}/summarize` `{account_id?, refresh?}` -> `SummaryOut`: topic, summary, `participants` (computed), `decisions/questions/commitments/deadlines/pending_responses` each with `quote` + `message_id` (link them to the message), `important_messages`, `next_actions`, `source`, `cached`, `dropped_unsupported`.
- `POST /classify` `{message_ids (<=20)}` -> `ClassifyOut` (category, priority, action_required, deadline_text, suspicious, signals). Labels only: nothing in the mailbox changes.
- `GET /important?days&limit` -> `ImportantOut` (a bounded scan; `scanned`, `more_exist`).
- `POST /extract-actions` `{thread_id}` -> `ActionListOut` (suggestions: `kind` commitment|request|suggestion, `direction`, `quote`, `deadline_text`, `deadline_date`, `suggested_date_text`, `status`).
- `GET /action-items?status&thread_id`, `POST /action-items/{id}/dismiss`, `POST /action-items/{id}/to-task` `{due_date?, priority?}`, `POST /action-items/{id}/to-reminder` `{remind_at}`, `POST /action-items/{id}/to-event` (always 409: no calendar is connected: show the message).

## Drafts (`mail_drafts.py`)
`POST /drafts` (manual), `POST /drafts/generate` (**LLM**, kind new|reply|followup, `thread_id`, `tone`, `length`, `to` for new emails, `action_item_id`), `GET /drafts?status=`, `GET/PATCH/DELETE /drafts/{id}`,
`POST /drafts/{id}/rewrite` (**LLM**, mode grammar|tone|shorten|expand|custom), `POST /drafts/{id}/subjects` (**LLM**, suggestions only), `POST /drafts/{id}/save-to-provider` (**provider**: keeps a copy in the mailbox's Drafts; sends nothing),
`GET /drafts/{id}/preview` -> exact rendering + `issues` + `ready_to_send`.
`DraftOut`: `status` GENERATED|PENDING_REVIEW|APPROVED|SENDING|SENT|FAILED|CANCELLED|UNKNOWN, `origin` ai_generated|user_written|ai_rewritten, `provider_saved`, `provider_stale`, `issues[]` (blocking ones stop sending: placeholders like `[date]`, no recipient, ...), `warnings`, `open_questions`, `editable`, `can_restore_previous` (PATCH `restore_previous:true`), `attachments[]`.
Attachments: `POST /drafts/{id}/attachments` (multipart `file`, max 5, allowlisted types), `DELETE /drafts/{id}/attachments/{attachment_id}`.

## Sending (`mail_send.py`) **provider**
1. `POST /drafts/{id}/send` -> `SendRequestOut {draft, execution (status AWAITING_CONFIRMATION, confirmation_expires_at), plan_hash, summary}`. Show the preview and `summary`; NOTHING is sent yet.
2. `POST /drafts/{id}/confirm-send` `{execution_id, plan_hash}` -> `ConfirmSendOut {draft, execution, outcome, message}`; `outcome`: `sent` (provider confirmed) | `failed` (provider refused; safe to review and retry) | `unknown` (may have been sent; NOT retried) | `not_sent` (refused before the provider was called, e.g. the draft changed or access was revoked).
3. `POST /drafts/{id}/cancel`, `POST /drafts/{id}/reconcile` (for UNKNOWN: looks in Sent mail), `POST /drafts/{id}/mark-unsent` (the user's own decision that an UNKNOWN send did not happen).
The generic Module 2 route `POST /executions/{id}/confirm {plan_hash}` also works; the email routes just add the draft binding.

## Follow-ups, insights, history (`mail_extras.py`, `mail_read.py`) **provider**
`GET /follow-ups?days=` -> `awaiting_your_reply[]`, `awaiting_their_reply[]`, `your_open_commitments[]` (+ `scanned_threads`, `more_exist`: it is a bounded scan). `POST /follow-ups/remind {thread_id, remind_at}` -> ONE reminder per conversation (`already_existed`).
`GET /insights?days=` -> counts from a bounded scan (`scanned`, `more_exist`, `unread`, `with_attachments_estimate`, `top_senders`, `by_weekday`, `by_day`, `classified`, `by_category`, `by_priority`, `drafts`, `action_items`).
`GET /history?limit&action` -> operations log (action, status ok|failed, error_category, latency, ids; never content).

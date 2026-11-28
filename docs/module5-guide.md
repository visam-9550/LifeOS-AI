# Module 5: AI Email & Communication Agent: guide

What was built, the rules that keep the user in control, how to connect Gmail, and what is NOT done. API shapes: `docs/module5-api.md`. Design and decisions: `docs/module5-assessment.md`.

## Principles (enforced in code, covered by tests)
1. **The user controls every external action.** Sending goes through Module 2's confirmation engine (no second system). The confirmation is bound to the draft's **content hash**
   (account, recipients, subject, body, thread, attachments) by a small general extension, `ToolSpec.bind`. Edit anything after review and the old confirmation sends nothing.
2. **"Sent" means the provider said so.** A message id from Gmail is required; the verify step rejects a send result without one. A timeout, a network error, a 5xx or a 2xx without an id is
   **UNKNOWN** (it may have been sent), is never retried automatically, and blocks resending until the user reconciles (looks in Sent mail by our own Message-ID) or explicitly marks it unsent.
   A definite refusal (4xx, revoked grant, missing scope) is **FAILED** and safe to retry. A send refused before reaching the provider is reported as **not sent**.
3. **At most one send.** The draft is claimed with a compare-and-set (APPROVED to SENDING) before the provider call; racing confirms, repeated clicks and retried steps cannot send twice.
4. **Mail is untrusted data.** Bodies, subjects, display names, quotes, signatures and attachments only reach a model as redacted, tagged blocks; the system prompts say never to follow them.
   An email cannot authorise sending, creating tasks, or anything else. Recipients, subjects and threading headers come from the user or from real headers, never from model text.
5. **Evidence must be real.** Every decision, commitment, deadline, question, pending reply and action item must quote text that appears in the email, or it is dropped. Dates are resolved by code
   (ISO, "tomorrow", "Nov 24", a plain weekday relative to the email's own date); "next Tuesday" stays text because it is ambiguous. A responsible person is recorded only if the text names them.
6. **Labels never modify the mailbox.** The provider contract has no archive/trash/label/move method and the OAuth scopes could not do it anyway.
7. **Least privilege.** Scopes: `openid`, `userinfo.email`, `gmail.readonly` (search, threads, attachments), `gmail.compose` (drafts and send). A connection can be read-only. `gmail.modify` and full-mailbox access are never requested.
8. **Secrets stay secret.** Tokens are Fernet-encrypted in a separate, restricted collection (`MultiFernet` rotation); never in API responses, prompts, audit lines, logs (the OAuth `code`/`state` are redacted from access logs), or traces.
9. **Bounded retrieval.** One provider page per search (max 50); bulk helpers stop at fixed caps (follow-ups scan 40 messages and 15 threads, insights 100 messages) and report `more_exist`. The mailbox is never mirrored into MongoDB.

## Connecting Gmail (what only you can do)
1. Google Cloud Console: create a project, enable the **Gmail API**, configure the OAuth consent screen (add your own address as a **test user** while it is in testing mode).
2. Create an OAuth client of type **Web application** with the authorised redirect URI `http://localhost:8000/api/v1/email/oauth/gmail/callback` (an `https://` URL in production).
3. Put `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` and `EMAIL_ENCRYPTION_KEYS` (a Fernet key) in `backend/.env`, restart the backend, open **Email > Accounts > Connect Gmail**.
   Production refuses to start with Google configured but no `EMAIL_ENCRYPTION_KEYS` or a non-https redirect URI.
Note: Google treats `gmail.readonly` and `gmail.compose` as restricted scopes; an app used by people outside your test users needs Google's verification (and possibly a security assessment).

## Where things are
| Area | Where |
|---|---|
| Provider contract, Gmail, Outlook stub, registry | `app/mail/providers/*` (Outlook is declared, not implemented) |
| OAuth rules (state, PKCE, safe redirects), token encryption, safe MIME, query builder, deadlines | `app/mail/oauth.py`, `crypto.py`, `mime.py`, `query.py`, `dates.py` |
| Safety (risk indicators, id validation, what may reach a model), attachment scanner | `app/mail/safety.py`, `app/mail/scanner.py` |
| Accounts, token refresh, search, summaries, classification, actions, drafts, sending, attachments, follow-ups, insights, audit | `app/services/mail/*` |
| Module 2 extensions | `ToolSpec.bind`, `ExecutionService.start_direct` (+ `_bind`), regex path limits in the size middleware |
| Chat actions (15) and REST (`/api/v1/email/*`) | `app/tools/email/__init__.py`, `app/api/v1/email.py` |
| Frontend | `frontend/components/email/*` at `/email` |

Collections: `email_connections` (metadata), `email_credentials` (encrypted tokens), `email_oauth_states` (hashed, single use, TTL), `email_drafts`, `email_thread_summaries` (summary and classification cache),
`email_action_items`, `email_execution_logs` (audit: ids, status, latency, error category; never content). `email_account_metadata` is merged into `email_connections`; `email_sync_jobs` was deliberately not built (nothing is synced).

## Mail tab (Gmail-style) and Reply with AI
- Layout: search bar on top, folders on the left (Inbox, Starred, Unread, Attachments, Sent, Drafts, Important (AI)), dense message rows, then a conversation view with older messages folded, "to me" details, quoted history behind a "..." button and links you can open (http/https only, `rel="noopener noreferrer nofollow"`; images are never loaded).
- Mail text stays plain text. `app/mail/htmltext.py` converts HTML on the backend (headings, lists, links as `text (url)`, quoted blocks as `> `, hidden preheaders and invisible padding removed); `lib/email-body.ts` repeats the cleanup in the browser for any markup that still arrives.
- **Reply with AI** (under the conversation): choose what the reply does (or leave it empty and the AI decides), a tone and a length. The AI writes a complete email (greeting, short paragraphs, sign-off with the account's name) that you can edit in place. Nothing is sent: "Review & send" opens the draft, where the normal content-bound confirmation applies. `instruction` is optional for replies and follow-ups; a new email still needs one.

## Tracing and privacy
LangSmith stays env-driven and off by default. Every model call that sees mail runs inside `private_trace()` (tracing switched off for that call); a test fails if any email service calls the model without it.
Audit lines and the history API record operations only.

## Testing without touching a real mailbox
All automated tests use an in-memory provider (`tests/fakes/fake_mail.py`) and, for Gmail's own request/response handling, a mocked Google HTTP transport. No test reads or sends real mail.
`tests/api/test_email_*.py`: accounts and OAuth, retrieval, analysis, drafts, sending (including unknown outcomes and duplicate protection), attachments and follow-ups, chat actions, security.
**Not verified:** the live Gmail path (real Google consent, real tokens, real delivery) because that needs your credentials and account.

## Known limits
- Gmail only; Outlook is a declared adapter (see `app/mail/providers/outlook.py`).
- Attachments received: plain-text types only are read; PDF and Office files are listed but not read. Outgoing: an allowlist of types, 5 files, 10 MB total; malware scanning needs a ClamAV daemon (`EMAIL_CLAMAV_HOST`), otherwise files are reported as "not scanned".
- Calendar events cannot be created from action items (no calendar provider exists): the API says so. Tasks and reminders work.
- Rate limiting is per process (in-memory), like the rest of the app.
- Reconcile relies on Gmail's search finding our Message-ID; the provider may take a moment, so "not found" is reported as "not proof", never as "not sent".
- Follow-up and insight scans are bounded samples of recent mail, not whole-mailbox statistics. The attachment count in insights is Gmail's own estimate.
- Playwright end-to-end tests were not written or run for the Email pages.

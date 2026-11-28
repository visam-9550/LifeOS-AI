# Module 5 add-on: personalised important mail and structured AI replies

How it was built on top of the existing Gmail integration (no new architecture), the rules that keep the user in control, the API, and what is NOT verified.

## What exists and was reused
| Need | Reused as-is | Added |
|---|---|---|
| Gmail OAuth, tokens, scopes | `AccountService`, `TokenManager` (no new scope: `gmail.readonly` + `gmail.compose` already cover reading, drafts and send) | nothing |
| Fetching mail | `SearchService` (bounded search, audit) | `get_messages(...)` (shared by the classifier and the new service) |
| Classification | `ClassifierService` (generic categories, still used by `/classify` and `/important`) | not replaced |
| LLM, tracing, quotes | `LLMProvider.structured`, `private_trace()`, `quote_is_real`, `email_block` (mail is untrusted data) | new prompts only |
| Drafts, save to Gmail, send | `DraftService`, `/save-to-provider`, Module 2 confirmation-bound send | structured replies, improve mode |
| Chat assistant | EMAIL agent tools | `FIND_IMPORTANT_EMAILS` |
| UI | Mail tab, `MailThread`, shared form components | dashboard, preferences, new reply panel |

## Important-email identification
Files: `app/schemas/mail_priority.py`, `app/mail/priority.py` (pure rules), `app/services/mail/preference_service.py`, `app/services/mail/priority_service.py`, routes in `app/api/v1/email.py`.

**Workflow (email intelligence):** load the user's settings -> bounded scan of recent inbox mail (max 30; or the ids asked for) -> reuse stored verdicts still valid for these settings -> the model drafts a verdict for the rest (batches of 10, shown the settings and fixed *hints*) -> the backend rules decide the result -> store -> return.

**The model drafts, the backend decides** (`app/mail/priority.py`):
- **Kind of mail first.** The model says what each email IS before rating it: `mail_type` (personal, transactional, notification, marketing, newsletter, social), the topic
  `category`, and `matched_kinds` (which of the user's chosen kinds it is). Hard evidence overrides the model: an unsubscribe header means mass mail, Gmail's Promotions/Social
  tabs mean marketing/social; "transactional" (the user's own bill, order, application, account) is never overridden.
- **Adverts never pass for the user's own matters.** Keywords match only personal or transactional mail, as whole words, or when the model names one of the user's own
  keywords as what the email is about. A course advert that says "interview" is not the user's interview. Marketing, newsletters and social mail match only through a
  listed sender, or when they really are a kind the user chose (job alerts for "Job opportunities"), and then at most *medium*. *Critical* is only for the user's own matters.
- **No stale ratings.** Results and analysis show only verdicts made with the CURRENT preferences; older ones are counted (`stale`) and the dashboard offers to re-analyse.
  Every scanned email gets a fresh verdict: batches of 5, and any email the model leaves out is asked about on its own (models often return only part of a long list).
- **Preferences decide what is important.** Once the user has said what matters (a kind of email, a sender, a keyword or an action), an email counts as important only if it matches at least one of those (a chosen category, a listed or VIP sender, a keyword literally or by meaning (the model must name one of the user's own keywords), a chosen action, or a sender/category the user keeps marking important). Mail that matches none is capped at *low* with the signal "Does not match your preferences", however urgent the model thinks it is. Preferences that only list what to rank lower do not define importance. With no preferences at all nothing is flagged as a match: the dashboard asks the user to set them (a clearly labelled "general AI suggestions" view is available) and counts, the dashboard and the chat tool list only matching mail.
- sender importance comes from the user's own list (address, domain, name, VIP), never from the model; a VIP sender is never below *high*;
- a deadline counts only if it is quoted from the email; *critical* needs a security alert, an urgent-category match or a quoted deadline, otherwise it becomes *high*;
- a kind the user excluded is ranked *low*, except mail that matters even when automated (banking, invoices, bills, security, government, support, interviews, meetings), and never when the sender is listed, a keyword hits or a deadline is quoted;
- unknown senders and automated mail are never assumed unimportant;
- unknown categories become `other`; action type and `requires_action` are made consistent.

**Learning from feedback:** corrections are stored as events (message id, sender address, category, action: no content). Two net corrections about a sender (three about a category) raise or lower similar mail by **one level**. It is never applied against an explicit setting (a VIP or listed sender, a chosen category, an excluded category), is shown in Preferences with its reason, can be switched off, removed per item or reset, and a later correction of the same message replaces the earlier one.

**Storage (all scoped to the user and the connected account):** `email_preferences` (settings, version, ignored learned items), `email_priority_results` (verdict + metadata, expires after 90 days, **never the email body**), `email_priority_feedback` (events, expire after 365 days). Saving settings bumps `version`, which makes stored verdicts stale so mail is re-rated.

### API (`/api/v1/email/priority/...`)
| Route | Purpose |
|---|---|
| `GET/PUT /preferences?account_id=` | read / save the settings (`options` lists every choice and label; `learned[]` shows what was learned) |
| `POST /analyze` `{days, limit, message_ids?, account_id?, refresh?}` | rate recent mail (reads mail, stores verdicts, changes nothing in the mailbox) |
| `GET /results?days&include_dismissed&account_id` | stored verdicts, no model call |
| `POST /feedback` `{message_id, action, priority?, category?}` | `mark_important` / `mark_not_important` / `change_priority` / `dismiss` / `correct_category` / `restore` |
| `DELETE /learned?kind&key` | forget one learned item, or all when omitted |

Each result has: `email_id, is_important, priority, category, sender_importance, requires_action, action_type, deadline, summary, importance_reason, recommended_action, confidence` plus `subject, sender_name, sender_email, received_at, signals[], user_corrected, dismissed`.

## Structured replies and "improve my reply"
Files: `app/mail/replyformat.py`, `DraftService.generate`, prompts in `app/prompts/mail.py`.
- The model returns **parts**: `greeting`, `paragraphs[]`, `closing`, `sign_off` (a phrase only) and `open_questions`. `assemble_reply` builds the email, removes duplicated greetings/closings/subject lines, and adds the **owner's name or saved signature** (the model never writes the name; with no name there is no name and no placeholder). The draft returns `structure` (`greeting, body[], closing, signature`) and `reply_mode`; the UI renders them as a formatted email. A manual edit clears `structure`.
- **Generate:** `POST /drafts/generate {kind:"reply", thread_id, instruction?, tone, custom_tone?, length}`. `instruction` is optional for replies (the AI decides); a new email still needs one. Tones: professional, formal, friendly, polite, casual, persuasive, apologetic, concise, technical, or `custom_tone`. Lengths: short, medium, detailed (`long` is accepted).
- **Improve:** the same call with `mode:"improve"` and `user_content`. Only facts the user wrote may appear (addresses, links, numbers are compared); an invented one triggers **one retry** naming it, then a refusal with nothing saved. A detail that went missing becomes a warning. The user's original is kept as the draft's "previous" version (`restore_previous`).
- Subject: `Re:` + the original subject, taken from the real thread; the user can edit it.
- Saving to Gmail (`/save-to-provider`) and sending are separate steps. **Sending always goes through the existing confirmation bound to the exact content.**

## Privacy and safety
Mail text reaches the model only inside tagged, untrusted blocks with calls untraced (`private_trace`); instructions in an email are ignored. Verdicts and feedback hold no bodies and expire. Nothing here can send, delete, archive, label or move mail. No new OAuth scope was requested.

## Frontend
`components/email/mail-priority*.tsx` (dashboard: groups, filters, cards with correction controls), `mail-preferences.tsx` + `mail-prefs-*.tsx` (settings), `mail-ai-reply.tsx`, `mail-reply-options.tsx`, `mail-email-preview.tsx` (reply panel), `types/email-priority.ts`, `services/email-priority.ts`, `lib/email-priority.ts`. The Mail tab's "Important (AI)" folder now opens the dashboard; the old `/important` endpoint is unchanged.

## Not verified / known limits
- Live Gmail and the live model: everything was tested against the in-memory provider and a scripted model, and the UI in a browser with a mocked API. Rating quality with the real model depends on its output and was not measured.
- Scans are bounded samples of recent mail (30 messages), not the whole mailbox.
- Learning is count-based and deliberately simple; it can only move a priority by one level.
- The email workflow is implemented as service pipelines called from the API and the chat tool (the existing pattern), not as a separate LangGraph graph.

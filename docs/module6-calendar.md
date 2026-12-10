# Module 6 — Google Calendar

Calendar is a capability of the user's **connected Google account**. It uses the same OAuth client, the same callback
(`/api/v1/email/oauth/gmail/callback`), the same encrypted tokens and the same refresh logic as Gmail. No new collections are needed.

## One-time setup (Google Cloud console, same project as Gmail)

1. **APIs & Services → Library → Google Calendar API → Enable.** Without this, every Calendar call fails with
   "The Google Calendar API is not enabled for this app's Google Cloud project".
2. **OAuth consent screen → Data access / Scopes → Add:**
   - `https://www.googleapis.com/auth/calendar.readonly`
   - `https://www.googleapis.com/auth/calendar.events`

   While the app is in *Testing* mode, only listed test users can connect.
3. You don't need a new redirect URI or new environment variables (`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` and
   `GOOGLE_OAUTH_REDIRECT_URI` are reused).

## How connecting works

- **Calendar page → View and edit** (or **View only**) starts the Google sign-in with the mail scopes the account already has, plus
  the Calendar scopes. A new Google account gets read-only Gmail plus Calendar.
- Reconnecting mail for an account that uses Calendar keeps asking for Calendar, so the permission is never lost silently.
- **Disconnect Calendar** stops LifeOS from using it (`calendar_enabled: false`) and leaves Gmail working. Google keeps the grant until
  the account is disconnected or the permission is removed in the Google account settings.

## Backend

| Piece | File |
|---|---|
| Google Calendar v3 client (only module that knows its JSON), error mapping | `app/calendar/google.py` |
| Service: status, connect, calendars, events, create/update/delete, availability, event lookup | `app/services/calendar_service.py` |
| REST API (`/api/v1/calendar/...`) | `app/api/v1/calendar.py` |
| Schemas | `app/schemas/calendar.py` |
| Calendar agent tools | `app/tools/calendar/__init__.py` |

Routes: `GET status`, `GET oauth/authorize`, `DELETE connection`, `GET calendars`, `GET events?start&end&calendar_id&q`,
`GET|PATCH|DELETE events/{calendar_id}/{event_id}`, `POST events` (optional `Idempotency-Key` header), `POST availability`.

### Rules

- Inputs are local wall-clock times in the user's **profile timezone**. Outputs are ISO with an offset, or dates for all-day events,
  where `end` is exclusive.
- **Creating is safe to retry:** the Google event id is derived from the idempotency key. A second insert gets Google's 409 and returns
  the existing event.
- **Writes that time out are reported as "may or may not have been saved"** (`calendar_write_outcome_unknown`). They are never retried
  automatically.
- Moving an event keeps its length. Read-only calendars and read-only connections refuse writes with a clear message.
- Event descriptions are written by other people, so the chat never renders them. The UI shows them as plain text only.

### Calendar agent (chat)

`LIST_EVENTS`, `GET_EVENT`, `CREATE_EVENT`, `UPDATE_EVENT`, `CANCEL_EVENT` (category C, always confirmed) and `CHECK_AVAILABILITY`.

- Creating or changing an event that **emails guests** asks for confirmation first.
- Update and cancel resolve the event once, when the plan is registered (`bind`). The confirmation names the exact event, and the
  step can only touch that event.

### Email action items

**Action items → Calendar event** creates a real event: all day on the deadline found in the email, or at a chosen time. The item is
claimed first, and the event id comes from the item, so it can never be created twice.

## Frontend

- `/calendar` has day, week, month and agenda views, a mini month, show/hide toggles per calendar, the current-time line, and a
  details dialog with Meet link, guests and replies, Edit and Delete. Create and edit use one form.
- The URL holds the view and date (`/calendar?view=week&date=2026-11-30`).
- Keyboard: `t` today, `←`/`→` previous/next, `d`/`w`/`m`/`a` change view.
- The dashboard has a **Today's schedule** card.
- Date maths lives in `lib/calendar-dates.ts` and is done in the profile timezone, never the browser's.

## Tests

- Backend: `tests/api/test_calendar.py`, using `tests/fakes/fake_calendar.py`, which runs the real request-building and parsing code.
- Frontend: `lib/calendar-dates.test.ts`, `components/calendar/calendar-workspace.test.tsx`, and the updated action-item tests.

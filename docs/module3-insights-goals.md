# Module 3 – Phase 6: insights and savings goals

Status: implemented and tested (frozen-clock tests with exact expected figures). Verified on the in-memory Mongo fake and a scripted
LLM only. The optional AI explanations have **not** been tried against a live model.

## Savings goals (tracking only: nothing moves money)

| Capability | Behaviour |
|---|---|
| Create / list / update | name, target, currency, optional target date, amount already saved. Update name, target, date (or clear it), status. |
| Contributions | "Money I set aside" entries (amount, date, note), appended atomically so simultaneous requests are all kept. |
| Completion | Automatic when saved >= target (also at creation, and when the target is lowered); or set by the user. Completed/cancelled goals take no more contributions. Reopening a goal that already reached its target requires raising the target. |
| Monthly estimate | remaining / months left, **rounded up** so paying it reaches the target; under one month left, the whole remainder; none if no date, an "overdue" flag if the date passed. |
| On track | Compares the estimate with contributions of the last 90 days / 3. **Unknown (null), not "no"**, when there is no date or no history, with a note saying so. |

The agent can create, list, update and record contributions. There is no transfer, payment or investment action: a request for one is rejected as an unsupported action.

## Insights

`GET /api/v1/finance/analytics/insights?period=month|last_month&explain=false&include_dismissed=false` (also the agent action
`GET_FINANCIAL_INSIGHTS`). Every insight carries: `supporting_data` (the exact figures), `period`, `calculation` (in words),
`limitations`, `confidence` (high/medium/low from how many transactions back it) and a summary written by code.

| Detector | Fires when | Minimum data |
|---|---|---|
| `spending_change` | spending is up/down >= 20% against the previous period (same elapsed days for a month in progress); >= 50% up is a warning | >= 3 expenses in both periods |
| `category_increase` | a category rose >= 30% and by >= 5% of last period's total (top 3) | >= 3 expenses in both periods, >= 2 in the category |
| `unusual_category` | a category so far is > 1.5x its average of the previous three months (top 2) | three earlier months with >= 3 expenses each |
| `recurring_payments` | active, medium/high-confidence recurring payments exist | >= 4 payments per pattern for "medium" |
| `negative_cashflow` | net < 0 in each of the last three full months | income and >= 3 transactions in each |
| `savings_rate_trend` | savings rate moves the same way three months running, >= 5 points overall | income in each of three months |
| `budget_alert` | an active budget crossed a threshold or is over (current month view only) | none beyond the budget |
| `goal_overdue` / `goal_behind` / `goal_close` | past its date / behind the estimate / >= 90% (current month view only) | behind needs a date and contribution history |

A check without enough data produces **nothing** and a note saying what it needed; it never fills the gap with a guess.
If the user has recorded nothing at all, the answer is "no insights", not an empty chart of zeros.

### AI explanations (optional, `explain=true`)

The model receives only the computed facts and may only reword them. Its text is kept only if **every number in it appears in the
facts** and it uses at least one of them, and it is at most 400 characters; otherwise it is discarded and the plain summary
stands. Accepted explanations are stored and reused; a rejected attempt is recorded so it is not paid for again until the data changes.
At most 5 model calls per request. Insights are stored (`financial_insights`, unique per user/key) so regenerating updates instead of
duplicating, and a user can dismiss one; a dismissal lasts until the underlying data changes.

## API additions

`POST/GET /finance/goals`, `PATCH /finance/goals/{id}`, `POST /finance/goals/{id}/contributions`, `GET /finance/analytics/insights`,
`POST /finance/analytics/insights/{id}/dismiss`. Agent actions: `UPDATE_SAVINGS_GOAL`, `ADD_TO_SAVINGS_GOAL`, `GET_FINANCIAL_INSIGHTS`.

## Known limits

* Detector thresholds are fixed constants (documented above), not per-user settings.
* The explanation guard checks numbers, not meaning: a model could still phrase a true number misleadingly. The deterministic summary is always shown alongside.
* Insights are computed on request (a few bounded scans), not on a schedule or pushed to the user.

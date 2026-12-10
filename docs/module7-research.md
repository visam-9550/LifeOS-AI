# Module 7: Research agent

Answers questions from the live web with numbered citations, compares options side by side, and summarises links. Every report is saved to the
user's research history (`/research`).

## Setup

Nothing extra is needed when `OPENAI_API_KEY` is set: research uses OpenAI's built-in web search tool. To use Tavily instead (page extracts,
good for deeper reports), set `TAVILY_API_KEY`. `RESEARCH_SEARCH_PROVIDER` (`auto` | `openai` | `tavily` | `none`) forces a choice.

With no search provider the research tools are **not registered**: the Research agent stays "not available yet" and the chat never pretends a
search happened. `GET /api/v1/research/status` says which provider is active.

## How a research run works

1. **Plan**: for `standard` (3 queries) and `deep` (5 queries) the model writes distinct search queries; `quick` searches the question as typed.
2. **Search**: queries run in parallel. Some failing is reported in the report (`searches_failed`); all failing stops the run with
   `research_unavailable` and nothing is written from the model's memory.
3. **Number sources**: unique pages across all searches (tracking parameters removed), taking each search's top results in turn.
4. **Write**: the model writes the report from the numbered sources only. Web content is passed as quoted, untrusted data.
5. **Check citations**: every `[n]` must point to a real source; invalid ones are removed. A report (or comparison table) with no valid
   citations is rewritten once; if it still has none, it carries a warning.
6. **Save**: the report, its sources and queries are stored in `research_reports`, scoped to the user. Chat runs dedupe on the execution's
   idempotency key, so a retry returns the saved report instead of searching again.

## Agent tools (Intent RESEARCH, all category A)

| Action | What it does |
|---|---|
| `RESEARCH_TOPIC` | Research a question (`quick` / `standard` / `deep`, optional `recency_days`) and write a cited report |
| `COMPARE_INFORMATION` | Compare 2-6 named options; criteria optional (chosen by the model otherwise); table + verdict with citations |
| `SEARCH_WEB` | One search, a list of links (not saved) |
| `OPEN_SOURCE` | Read and summarise a link the user gave |
| `LIST_RESEARCH`, `GET_RESEARCH` | Saved research history |

The chat reply is the report as text, then the cited sources with their links, then `Full report: /research/<id>`. The chat makes links clickable.

## Reading links safely

`app/research/reader.py` only reads public `http`/`https` pages on ports 80/443. Every hostname is resolved, and every address must be public:
loopback, private, link-local (cloud metadata), carrier-grade NAT, multicast and reserved ranges are refused. Redirects are followed by hand
and each hop is checked again. Size and time limits apply; only HTML and plain text are read; scripts, styles and page chrome are stripped.

Sites that refuse automated readers (HTTP 401/403/429, e.g. Wikipedia) are summarised from what web search found about the page instead, and
the report says so. The reader identifies itself honestly and never disguises itself as a browser.

Known limit: the address check and the fetch resolve DNS separately, so a hostile DNS server could in theory answer differently the second time
(DNS rebinding). Deployments that need a hard guarantee should also block private ranges at the network level.

## REST API

`GET /research/status`, `POST /research` (question, depth, recency_days), `POST /research/compare` (options, criteria, context),
`POST /research/read` (url, question), `GET /research/reports?q=`, `GET|DELETE /research/reports/{id}`. Running research is rate limited
(`RATE_LIMIT_RESEARCH_PER_MINUTE`, default 6).

## Timing

Quick ~10 s, standard ~20-30 s, deep ~45-90 s. The Next.js proxy timeout is raised to 240 s (`experimental.proxyTimeout`). A hosting proxy in
front of the app (Netlify, a load balancer) may have its own shorter limit; use `quick`/`standard` there or raise that limit.

## Tests

`tests/api/test_research.py` (service, REST, chat, isolation, retries, fallbacks) and `tests/unit/test_research_units.py` (SSRF guard, reader,
HTML cleanup, citations, OpenAI result parsing) use `tests/fakes/fake_search.py`; no test reaches the internet. Frontend:
`lib/research-text.test.ts`, `lib/linkify.test.ts`, `components/research/research-workspace.test.tsx`, and the `research` e2e spec.

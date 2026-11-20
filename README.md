# LifeOS AI – Module 1: Central AI Assistant

Next.js + FastAPI + MongoDB + LangGraph. Users register/log in, chat with an assistant that keeps conversation context,
classifies each request into one or more intents (GENERAL, PLANNER, FINANCE, LEARNING, EMAIL, CALENDAR, MEMORY, RESEARCH,
SHOPPING), explains why, and prepares hand-off metadata for future specialist agents (not executed in this module).

Docs: [architecture](docs/architecture.md) · [API](docs/api.md)

```
frontend/        Next.js 16 (App Router, TS, Tailwind 4, shadcn-style UI, zustand, zod)
backend/         FastAPI, PyMongo async, LangChain + LangGraph, tests/, evals/
infrastructure/  docker-compose.yml
docs/            architecture.md, api.md
_legacy_scaffold/  the pre-existing stub code, kept as a backup (safe to delete)
```

## Setup (local)

Prerequisites: Python 3.12+ (tested 3.13), Node 20.9+ (22 recommended), a MongoDB (local or Atlas), an OpenAI or Gemini key.

```powershell
# 1. Backend
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
copy backend\.env.example backend\.env      # then edit: SECRET_KEY, MONGODB_URL, OPENAI_API_KEY (or GOOGLE_API_KEY + LLM_PROVIDER=gemini)
cd backend ; uvicorn app.main:app --reload --port 8000

# 2. Frontend (second terminal)
cd frontend ; npm install ; npm run dev       # http://localhost:3000  (proxies /api/v1 to http://localhost:8000; override with BACKEND_URL)
```
Generate a secret: `python -c "import secrets;print(secrets.token_urlsafe(48))"`.
Without an LLM key the app still runs; chat returns a clear `llm_not_configured` error.

**Docker:** `docker compose -f infrastructure/docker-compose.yml up --build` (needs `SECRET_KEY` and an LLM key in `backend/.env`).

## Tests and evaluation
```powershell
cd backend ; pytest                         # full suite (in-memory Mongo fake + scripted LLM; see docs/module2-phase2.md for counts)
$env:TEST_MONGODB_URL="mongodb://localhost:27017" ; pytest   # same suite on a REAL MongoDB (+ index checks)
python -m evals.run_intent_eval             # REAL provider on evals/intent_dataset.json (59 cases) -> accuracy, macro P/R/F1, multi-intent EM, clarification acc., latency
cd frontend ; npm test ; npm run test:e2e ; npm run typecheck ; npm run lint
```
The LLM test double only exercises the pipeline; it says nothing about model quality. **No intent-accuracy numbers are
claimed**: the dataset labels are the authors' own, and results require running the eval with your key.

## Known limitations
* **Not yet verified against real services:** no real MongoDB and no live LLM were available when this was built (the Docker
  engine would not start). Backend tests ran on an in-memory fake; the full stack was smoke-tested (register → CSRF → chat → SSE
  through the Next proxy) with the fake DB and scripted LLM. Run the real-Mongo test command above and the intent eval, then do a
  manual pass with your key, before relying on it.
* Rate limiter and in-flight lock are per process (use Redis for multiple instances).
* No password reset / email verification (no email service); the forgot-password page says so.
* Refresh-token reuse detection (revoking the whole session family) is not implemented; rotation is.
* Token budgeting uses a ~4 chars/token estimate. Conversation list UI loads the first 30 conversations.
* Docker images were not built/run here. `npm audit` flags dev-only test tooling (needs Node 22 for vitest 4+).

## Remaining for Module 2
Specialist agents behind `agents/registry.py` + `agent_handoff`, long-term Memory Agent, password reset/email verification,
Redis-backed limits, refresh-reuse detection, observability (LLM tracing), CI pipeline.

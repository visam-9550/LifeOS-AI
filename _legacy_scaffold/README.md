# LifeOS AI - Module 1

LifeOS AI is a Next.js chat client backed by FastAPI, MongoDB, and a LangGraph assistant workflow. This module supports authenticated users, conversation persistence, context-limited history, structured intent classification, and future specialist-agent handoffs.

## Local setup

1. Start MongoDB locally or provide a MongoDB Atlas URL.
2. Copy `backend/.env.example` to `backend/.env`, set a random `SECRET_KEY` of at least 32 characters, and configure `OPENAI_API_KEY`.
3. Install and start the backend:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:PYTHONPATH = (Get-Location).Path
uvicorn app.main:app --reload --port 8000
```

4. Install and start the frontend in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000/register`. The LLM key is intentionally backend-only. If it is absent, chat returns a clear `llm_not_configured` error.

## API

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`
- `POST/GET /api/v1/conversations`
- `GET/PATCH/DELETE /api/v1/conversations/{conversation_id}`
- `GET /api/v1/conversations/{conversation_id}/messages`
- `POST /api/v1/assistant/chat`, `POST /api/v1/assistant/classify-intent`

Authentication uses an HttpOnly SameSite cookie. Conversation and message queries are scoped to the authenticated user. MongoDB creates unique normalized email and conversation/message ownership indexes on startup.

## Tests

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
pytest
```

The assistant provider is injected at the service boundary for integration tests; no API credentials are required for password/schema unit tests.

## Current scope

Specialist agents are represented as validated handoff metadata but are not executed yet. Streaming responses, email verification, password reset, CSRF tokens for cross-site deployments, and Module 2 specialist implementations remain follow-up work.

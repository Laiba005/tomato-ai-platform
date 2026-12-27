# Tomato AI Gateway — Day 1 starter

A learning scaffold for the Tomato AI platform assignment.

## Requirements
- Python 3.11+
- An API key for OpenAI and/or Anthropic

## Setup (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and add provider API keys. Set model IDs that are enabled for your accounts.

## Run

```powershell
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs

## Test

```powershell
curl.exe http://127.0.0.1:8000/health
```

```powershell
curl.exe -X POST http://127.0.0.1:8000/v1/chat/completions `
  -H "Content-Type: application/json" `
  -H "Authorization: Bearer dev-tomato-key" `
  -d '{"model":"auto","messages":[{"role":"user","content":"Say hello in one sentence."}],"stream":false}'
```

## Current scope / limitations

- One local development API key, not yet database-backed per-team keys.
- `auto` prefers OpenAI and falls back to Anthropic.
- Non-streaming text chat only in this first milestone.
- No tool calls, budgets, semantic cache, persistent traces or production-grade retry/circuit-breaker logic yet.
- Do not expose this development service publicly. Do not commit `.env` or real credentials.

The next milestone adds streaming, tool calls, team policies, retries, circuit breaker and the required chaos header.

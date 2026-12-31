# TicketPilot — AI-Powered Order Support Agent
SkillMe AI Engineer Internship, Week 1. Ask about an order in plain language; a Groq LLM decides when to call a Python lookup.

## Concepts
An **LLM** is a model trained on large amounts of text to understand and generate language. **Tool calling** lets it request a function with structured arguments; your code runs it. This grounds agent answers in real data instead of guesses.

## How it works
```mermaid
sequenceDiagram
  Browser->>FastAPI: POST /chat
  FastAPI->>Groq: message + tool schema
  Groq-->>FastAPI: tool call
  FastAPI->>Python: lookup_order_status
  Python-->>FastAPI: order dict
  FastAPI->>Groq: tool result
  Groq-->>Browser: final answer (via FastAPI)
```

Stack: Python 3.11+, FastAPI, Groq SDK, Pydantic, HTML/CSS/JS, pytest. Code is in `app/`, tests in `tests/`.

## Setup
PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
Git Bash:
```bash
python -m venv .venv && source .venv/Scripts/activate
pip install -r requirements.txt && cp .env.example .env
```
Create a key at console.groq.com and put it after `GROQ_API_KEY=` in `.env`.

Run: `uvicorn app.main:app --reload`, then open http://127.0.0.1:8000

Test: `python -m pytest`

## Examples
| Question | Expected (wording varies) |
|---|---|
| Where is my order A123? | Shipped, expected 2026-12-26 |
| Has order B456 been delivered? | Yes, delivered |
| Status of Z999? | Order not found |
## Internship

This project was built during the remote [AI engineer internship](https://www.skill-me-intern.in/internships/ai-engineer?utm_source=github&utm_medium=readme&utm_campaign=project_readme) at [SkillMe](https://www.skill-me-intern.in/?utm_source=github&utm_medium=readme). Each weekly milestone was reviewed and approved by the SkillMe team.

[![SkillMe AI engineer internship](https://img.shields.io/static/v1?label=SkillMe&message=AI%20engineer%20internship&color=4f46e5)](https://www.skill-me-intern.in/portfolio.html?student_id=3419)

Verified Proof of Work: https://www.skill-me-intern.in/portfolio.html?student_id=3419
## Security
The key stays in `.env` (ignored by Git) and is never sent to the browser. Data is fictional. There is no authentication, so do not deploy with real customer data.

## Screenshots
_Add dashboard, chat, tool panel and terminal log captures here._

# TicketPilot — Week 2 Multi-Tool Triage Agent

TicketPilot preserves the Week 1 order-support chat and adds a Week 2 support-ticket triage agent. The FastAPI backend uses the existing Groq SDK/model, genuine multi-turn tool calling, fake support tickets, and a five-round tool safety cap.

## Architecture

```text
Browser / Week 2 triage panel
  -> FastAPI /chat or /triage/all
  -> Groq chat.completions.create with 3 tool schemas
  -> model requests classify_ticket_category / lookup_order_status / check_refund_eligibility
  -> Python executes tool and returns JSON
  -> model receives tool result and continues
  -> final customer reply
```

Week 1 files remain in place: `app/main.py`, `app/agent.py`, `app/tools.py`, `app/database.py`, `app/config.py`, `app/static/*`, and tests. Week 2 adds `tickets.json`, refund fake data, classification/refund tools, a runner, `/tickets`, `/triage/all`, and a frontend triage panel.

## Tools

- `classify_ticket_category(text)` — keyword rules return `billing`, `shipping`, `bug`, or `other`, plus matched keywords and reason.
- `check_refund_eligibility(order_id)` — checks fictional order data and returns eligible/ineligible with a clear reason.
- `lookup_order_status(order_id)` — preserves the Week 1 order lookup.

The system prompt requires classification for every ticket, order lookup for status questions, and both classification and refund eligibility for refund requests with an order ID. It requires gathering relevant context before drafting, prohibits inventing facts, and asks for missing order IDs.

## Setup (Git Bash)

```bash
cd "/d/SKILLME TASKS/TicketPilot/TicketPilot"
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Create a key at `console.groq.com`, then edit `.env` and set `GROQ_API_KEY=`. Keep `GROQ_MODEL=openai/gpt-oss-120b` or use another Groq model. `.env` is private and ignored by Git.

## Run Week 1 and Week 2

```bash
source .venv/Scripts/activate
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`. Week 1 chat remains at the top; Week 2 triage panel is in the `Week 2 Triage` section. Click `Run all 12 tickets`.

Run all 12 in the terminal:

```bash
source .venv/Scripts/activate
python -m app.week2_runner
```

The runner prints JSON containing ticket ID, subject, suggested category, tool calls and arguments, tool results, and final drafted reply.

## Tests

```bash
source .venv/Scripts/activate
python -m pytest
```

Targeted Week 2 tests:

```bash
python -m pytest tests/test_tools.py tests/test_agent.py -v
```

Tests cover both new tools, classification, refund eligibility, unknown orders, multi-tool execution, and safety-cap behavior.

## Example output

```json
{
  "ticket_id": "TP-1001",
  "subject": "Duplicate charge and refund request",
  "suggested_category": "billing",
  "tool_calls": [
    {"name": "classify_ticket_category", "arguments": {"text": "..."}},
    {"name": "check_refund_eligibility", "arguments": {"order_id": "A123"}}
  ],
  "tool_results": [
    {"category": "billing", "matched_keywords": ["refund", "charge", "duplicate"]},
    {"eligible": true, "order_id": "A123", "reason": "Delivered 12 days ago..."}
  ],
  "final_drafted_reply": "Hello..., I understand the concern..."
}
```

The exact model wording varies.

## Verify every Week 2 requirement

```bash
# 1. Fake tickets
python -c "import json; d=json.load(open('tickets.json')); print(len(d)); print(d[0])"

# 2-3. New tools and system prompt
python -c "from app.tools import classify_ticket_category,check_refund_eligibility; print(classify_ticket_category('duplicate charge')); print(check_refund_eligibility('A123'))"
grep -n "You are TicketPilot" app/agent.py

# 4-5. Genuine loop, multiple tools, five-round cap
python -m pytest tests/test_agent.py -v

# 6-7. Run all 12; refund ticket uses both tools
python -m app.week2_runner > week2_output.json
python -c "import json; d=json.load(open('week2_output.json')); print(len(d)); print([x['ticket_id'] for x in d]); r=next(x for x in d if x['ticket_id']=='TP-1001'); print([c['name'] for c in r['tool_calls']])"

# 8. Unknown order and safety behavior
python -m pytest tests/test_tools.py tests/test_agent.py -v

# 9. Manual review: inspect all outputs and category decisions
cat week2_output.json

# 10. README and setup are this file
grep -n "Week 2\|Run all 12\|Architecture\|Example output" README.md

# 11. .env remains private and ignored
git check-ignore -v .env
git status --ignored --short | grep -E "(^!! |^!!$).*\\.env($|/)"
```

For browser display, run the server and click `Run all 12 tickets`. For API display:

```bash
curl -s -X POST http://127.0.0.1:8000/triage/all | python -m json.tool
curl -s http://127.0.0.1:8000/tickets | python -m json.tool
```

## Manual review note

The 12-ticket live review found one incorrect tool decision: `TP-1004` (“Wrong item received”) was classified correctly as shipping, but the model also called `check_refund_eligibility` even though the customer did not explicitly ask for refund eligibility. The system prompt and refund tool description were tightened to use eligibility only for explicit eligibility questions and not for wrong-item complaints, refund status, or shipping questions. The affected ticket was rerun and verified to call classification only, with no refund eligibility tool.

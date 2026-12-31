# TicketPilot — Week 3 RAG Policy-Grounded Replies

TicketPilot is a FastAPI support assistant that preserves the Week 1 order lookup and Week 2 multi-tool triage agent. Week 3 adds retrieval-augmented generation (RAG) over a local demo company policy knowledge base.

The existing Groq model/environment configuration is unchanged. `GROQ_MODEL` still defaults to `openai/gpt-oss-120b`.

## Week 3 architecture

```text
Customer ticket / chat message
  -> FastAPI /chat or /triage/all
  -> Groq chat.completions.create with 4 tool schemas
  -> model can call classify_ticket_category / lookup_order_status
     / check_refund_eligibility / search_policy_docs
  -> Python executes tools
  -> policy search chunks text, embeds query/chunks, cosine-ranks chunks
  -> retrieved source filename/chunk/text is returned to Groq
  -> model drafts a reply with separate Policy evidence
  -> final answer and policy_evidence are returned
```

The existing five-round tool safety cap and multi-tool loop remain in place. The model is instructed to call `search_policy_docs` before drafting replies involving refunds, shipping deadlines, cancellations, returns, escalation, or other policy claims.

## Policy knowledge base

`policies/` contains five fictional demo-company documents:

- `refund_policy.txt` — 30-day standard refund window, unopened condition, approval, original payment method, duplicate-charge boundary, and 5–10 business-day estimate.
- `shipping_policy.txt` — 3–5 business-day processing, 5–7 transit, 8–12 delivery estimate, address-change boundary, tracking review, and lost-package rule.
- `cancellation_policy.txt` — Pending/Processing cancellation before shipment, approval, and refund timing.
- `return_policy.txt` — 30-day standard return, unopened/original packaging condition, approval, labels, shipping cost, and inspection.
- `escalation_policy.txt` — human escalation, safety/fraud routing, 2-business-day review, and cannot-confirm behavior.

These are realistic demonstration rules only. They are not SkillMe policies or any real company's policies.

## Chunking and embedding cache

`app/policy_rag.py` implements `chunk_text()`:

- Paragraphs are split into sentences.
- Sentences are accumulated to a maximum of 900 characters.
- A 100-character overlap is retained between chunks.
- Long sentences are split safely.

Each chunk receives a genuine dense semantic embedding from `sentence-transformers`:

- Model: `all-MiniLM-L6-v2`.
- Output: 384-dimensional dense vector.
- `normalize_embeddings=True` produces unit-length vectors for cosine similarity.
- The model is loaded lazily once per Python process and reused.
- The embedding model is separate from the Groq chat model.
- On first use, sentence-transformers downloads the model files from Hugging Face unless they are already cached.
- If the dependency or model files are unavailable, the application raises a clear `EmbeddingModelError`.

The cache is `app/policy_embeddings.json`, with cache version 2. The cache key remains `sha256(chunk_text)`. If a chunk is unchanged, its cached semantic vector is reused. Changed chunks receive a new SHA-256 key and new embedding. Cache version 2 invalidates the older hashed-vector cache because those vectors are not semantic. The cache is loaded on search and unchanged vectors are not regenerated on every application run.

## Retrieval tool workflow

`search_policy_docs(query: str, top_k: int = 3)`:

1. Validates the query and positive integer `top_k`.
2. Embeds the query with `all-MiniLM-L6-v2`.
3. Computes cosine similarity against every policy chunk.
4. Keeps chunks at or above the 0.45 semantic relevance threshold.
5. Sorts descending by cosine similarity and returns up to `top_k`.
6. Returns `source`, `chunk_index`, `chunk_count`, chunk text, and similarity.
7. Safely returns an empty result and honest message for empty/irrelevant queries.

The tool schema is added to `TOOL_SCHEMAS`, dispatch is added to `TOOLS`, and `execute()` validates optional integer `top_k` alongside existing string arguments.

## Grounding and citations

The system prompt requires policy retrieval before policy-related drafting. Retrieved content is sent back to Groq as a tool result and becomes model context.

For refund questions, the model is instructed to acknowledge customer-provided delivery timing,
item-condition, and packaging facts; explain which conditions appear to be met; and identify which
conditions remain unverified. The 30-calendar-day review window and unused/unopened/original-packaging
conditions are used only when present in retrieved refund evidence. Final eligibility is not confirmed
from customer statements alone. An order ID is requested when order-specific verification is needed.

Final answers use:

```text
Customer reply:
<customer-facing reply>

Policy evidence:
- <source filename>, chunk <n>/<count>: <retrieved chunk>
```

This keeps evidence separate from the customer-facing reply. Citations are generated only from actual retrieval results. If no relevant chunk exists, the agent says the requested policy cannot be confirmed and does not invent a rule, deadline, condition, promise, or citation.

## Setup (Git Bash)

```bash
cd "/d/SKILLME TASKS/TicketPilot/TicketPilot"
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```text
GROQ_API_KEY=your_key
GROQ_MODEL=openai/gpt-oss-120b
```

Install `sentence-transformers==3.4.1` from `requirements.txt`. This dependency installs the transformer/torch stack required for the local embedding model.

The first policy search downloads `all-MiniLM-L6-v2` if it is not already cached. Internet access or an existing Hugging Face model cache is required for that first download. Subsequent runs reuse the cached model files and the JSON embedding cache.

## Run

```bash
source .venv/Scripts/activate
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`. The Week 2 triage panel remains available and now displays policy evidence for policy-grounded tickets.

Run all 12 sample tickets in the terminal:

```bash
source .venv/Scripts/activate
python -m app.week2_runner
```

The runner prints ticket category, tool calls, tool results, final drafted reply, and `policy_evidence`.

An offline deterministic demonstration can run the agent dispatch against three existing policy-related tickets
without using the Groq API:

```bash
python -m app.week3_demo
```

It executes actual `search_policy_docs` retrieval for TP-1001, TP-1002, and TP-1009, then prints tool order,
retrieved policy evidence, citations, and a sample grounded reply. It is a demonstration only; the live Groq
batch requires a valid `GROQ_API_KEY`.

## Tests

Complete suite:

```bash
source .venv/Scripts/activate
python -m pytest
```

Targeted RAG tests:

```bash
python -m pytest tests/test_rag.py tests/test_tools.py tests/test_agent.py -v
```

RAG tests cover chunking, cache reuse, cosine similarity, retrieval, source attribution, policy retrieval before drafting, unknown-policy cannot-confirm behavior, and Week 2 agent/tool regressions.
## Sample output

```json
{
  "ticket_id": "TP-1002",
  "subject": "Where is my keyboard?",
  "tool_calls": [
    {"name": "classify_ticket_category", "arguments": {"text": "..."}},
    {"name": "lookup_order_status", "arguments": {"order_id": "B456"}},
    {"name": "search_policy_docs", "arguments": {"query": "shipping deadline tracking delay delivery estimate", "top_k": 3}}
  ],
  "policy_evidence": [
    {
      "source": "shipping_policy.txt",
      "chunk_index": 1,
      "chunk_count": 3,
      "text": "Standard processing takes...",
      "similarity": 0.42
    }
  ],
  "final_drafted_reply": "Customer reply:\n...\n\nPolicy evidence:\n- shipping_policy.txt, chunk 1/3: Standard processing takes..."
}
```

Exact tool calls and model wording vary. The live Week 3 sample run must be inspected for at least three refund/shipping/policy-related tickets.

## Examples

| Question | Expected (wording varies) |
|---|---|
| Where is my order A123? | Shipped, expected 2026-12-26 |
| Has order B456 been delivered? | Yes, delivered |
| Status of Z999? | Order not found |

## Internship

This project was built during the remote [AI engineer internship](https://www.skill-me-intern.in/internships/ai-engineer?utm_source=github&utm_medium=readme) at [SkillMe](https://www.skill-me-intern.in/?utm_source=github&utm_medium=readme). Each weekly milestone was reviewed and approved by the SkillMe team.

[![SkillMe AI engineer internship](https://img.shields.io/static/v1?label=SkillMe&message=AI%20engineer%20internship&color=4f46e5)](https://www.skill-me-intern.in/portfolio.html?student_id=3419)

Verified Proof of Work: https://www.skill-me-intern.in/portfolio.html?student_id=3419

## Security

The key stays in `.env` (ignored by Git) and is never sent to the browser. Data is fictional. There is no authentication, so do not deploy with real customer data.

## Exact Git Bash commands

```bash
cd "/d/SKILLME TASKS/TicketPilot/TicketPilot"
source .venv/Scripts/activate
python -m uvicorn app.main:app --reload
```

In another Git Bash:

```bash
cd "/d/SKILLME TASKS/TicketPilot/TicketPilot"
source .venv/Scripts/activate
python -m pytest
python -m app.week2_runner > week3_output.json
python -c "import json; d=json.load(open('week3_output.json')); print([(x['ticket_id'], [c['name'] for c in x['tool_calls']], len(x['policy_evidence'])) for x in d])"
```

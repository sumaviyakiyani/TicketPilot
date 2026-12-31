import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
import groq
from . import config
from .agent import DailyQuotaError, run_agent

TICKET_FILE = Path(__file__).resolve().parents[1] / "tickets.json"

def load_tickets():
    with TICKET_FILE.open(encoding="utf-8") as handle:
        return json.load(handle)

def ticket_message(ticket):
    return (f"Ticket ID: {ticket['ticket_id']}\nSubject: {ticket['subject']}\n"
            f"Body: {ticket['body']}\nCustomer email: {ticket['customer_email']}\n"
            f"Order ID: {ticket.get('order_id', 'not provided')}")

def triage_ticket(ticket, client, model):
    result = run_agent(ticket_message(ticket), client, model)
    category = None
    for call in result["tool_calls"]:
        if call["name"] == "classify_ticket_category":
            category = call["result"].get("category")
            break
    return {"ticket_id": ticket["ticket_id"], "subject": ticket["subject"],
            "suggested_category": category, "tool_calls": result["tool_calls"],
            "tool_results": result["tool_results"], "final_drafted_reply": result["final_answer"],
            "policy_evidence": result["policy_evidence"],
            "safety_cap_reached": result.get("safety_cap_reached", False)}

def run_all(client, model):
    return [triage_ticket(ticket, client, model) for ticket in load_tickets()]

def main():
    if not config.api_key():
        raise SystemExit("GROQ_API_KEY is missing. Add it to .env and retry.")
    client = groq.Groq(api_key=config.api_key(), timeout=30, max_retries=0)
    try:
        with redirect_stdout(sys.stderr):
            results = run_all(client, config.model())
    except DailyQuotaError as error:
        raise SystemExit(str(error)) from error
    except groq.RateLimitError:
        raise SystemExit(
            "Groq rate limit was reached after retries. "
            "Wait a moment, then retry the 12-ticket batch.") from None
    print(json.dumps(results, indent=2, ensure_ascii=True))

if __name__ == "__main__":
    main()

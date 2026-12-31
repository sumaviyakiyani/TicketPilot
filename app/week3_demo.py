import json
from types import SimpleNamespace as NS
from .week2_runner import load_tickets, ticket_message
from .agent import run_agent


def tool_call(name, arguments, call_id):
    return NS(id=call_id, function=NS(name=name, arguments=json.dumps(arguments)))


def response(content=None, calls=None):
    return NS(choices=[NS(message=NS(content=content, tool_calls=calls))],
              model_dump=lambda: {"content": content})


class OfflineDemoClient:
    def __init__(self, calls, reply_text):
        self.calls = calls
        self.reply_text = reply_text
        self.attempt = 0
        self.chat = NS(completions=self)

    def create(self, **kwargs):
        self.attempt += 1
        if self.attempt == 1:
            return response(calls=self.calls)
        search_result = None
        for message in kwargs["messages"]:
            if message["role"] == "tool":
                result = json.loads(message["content"])
                if "results" in result:
                    search_result = result
        evidence = search_result["results"] if search_result else []
        evidence_text = "\n".join(
            f"- {item['source']}, chunk {item['chunk_index']}/{item['chunk_count']}: {item['text']}"
            for item in evidence)
        final = f"Customer reply:\n{self.reply_text}\n\nPolicy evidence:\n{evidence_text}"
        return response(final)


def main():
    tickets = {ticket["ticket_id"]: ticket for ticket in load_tickets()}
    demos = [
        ("TP-1001", [
            tool_call("classify_ticket_category", {"text": "Duplicate charge and refund request"}, "1"),
            tool_call("search_policy_docs", {"query": "refund duplicate charge eligibility approval", "top_k": 3}, "2"),
        ], "A duplicate charge requires billing review. This policy check does not confirm that a refund was processed."),
        ("TP-1002", [
            tool_call("classify_ticket_category", {"text": "Where is my keyboard shipping status"}, "1"),
            tool_call("lookup_order_status", {"order_id": "B456"}, "2"),
            tool_call("search_policy_docs", {"query": "shipping deadline delivery estimate", "top_k": 3}, "3"),
        ], "The order status tool shows the order details. The shipping policy provides an estimated delivery window."),
        ("TP-1009", [
            tool_call("classify_ticket_category", {"text": "Change delivery address before shipment"}, "1"),
            tool_call("lookup_order_status", {"order_id": "E202"}, "2"),
            tool_call("search_policy_docs", {"query": "change delivery address before shipment", "top_k": 3}, "3"),
        ], "The address-change policy only permits confirmation before shipment; support must confirm the order state."),
    ]
    output = []
    for ticket_id, calls, reply_text in demos:
        client = OfflineDemoClient(calls, reply_text)
        result = run_agent(ticket_message(tickets[ticket_id]), client, "offline-demo")
        output.append({
            "ticket_id": ticket_id,
            "tool_calls": [call["name"] for call in result["tool_calls"]],
            "policy_evidence": result["policy_evidence"],
            "final_drafted_reply": result["final_answer"],
        })
    print(json.dumps(output, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()

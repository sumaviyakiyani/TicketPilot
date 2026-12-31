import json
import httpx
import groq
from types import SimpleNamespace as NS
import pytest
from app import agent as app_agent
from app.agent import (DailyQuotaError, create_chat_completion, rate_limit_kind,
                       run_agent, execute)
from app.agent import SYSTEM

def reply(content=None, calls=None):
    return NS(choices=[NS(message=NS(content=content, tool_calls=calls))], model_dump=lambda: {"content":content})
def call(oid, i="1"):
    return NS(id=i, function=NS(name="lookup_order_status", arguments=json.dumps({"order_id":oid})))
def tool_call(name, args, i="1"):
    return NS(id=i, function=NS(name=name, arguments=json.dumps(args)))
class Fake:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []
        self.chat = NS(completions=self)
    def create(self, **kw):
        self.seen.append(json.loads(json.dumps(kw)))
        return self.replies.pop(0)

def rate_error(message="temporary", headers=None):
    request = httpx.Request("POST", "http://groq.test/chat")
    response = httpx.Response(429, request=request, headers=headers or {})
    return groq.RateLimitError(message, response=response, body={"error": {"message": message}})

@pytest.mark.parametrize("oid,found", [("A123",True),("ZZZ9",False)])
def test_round_trip(oid, found, capsys):
    c = Fake(reply(calls=[call(oid)]), reply("done"))
    out = run_agent("status?", c, "m")
    sent = c.seen[1]["messages"][-1]
    assert sent["tool_call_id"] == "1" and json.loads(sent["content"])["found"] is found
    assert "RAW LLM RESPONSE" in capsys.readouterr().out
    if found:
        assert out["final_answer"].startswith("done")
        assert "Order details:" in out["final_answer"]
        assert "Status: Shipped" in out["final_answer"]
        assert "Product: Wireless Headphones" in out["final_answer"]
        assert "Expected delivery: 2026-12-26" in out["final_answer"]
        assert "Tracking number: TP-10001" in out["final_answer"]
    else:
        assert out["final_answer"] == "done"
def test_multiple_calls():
    c = Fake(reply(calls=[call("A123"), call("B456","2")]), reply("ok"))
    assert len(run_agent("x", c, "m")["tool_results"]) == 2
def test_no_tool():
    assert run_agent("hi", Fake(reply("Hello")), "m")["tool_calls"] == []
@pytest.mark.parametrize("name,raw", [("os_system","{}"), ("lookup_order_status","{bad"), ("lookup_order_status","{}")])
def test_rejects(name, raw): assert "error" in execute(name, raw)[1]
def test_round_limit():
    out = run_agent("x", Fake(*[reply(calls=[call("A123")]) for _ in range(6)]), "m")
    assert out["safety_cap_reached"] is True
    assert "safety limit" in out["final_answer"]
def test_multi_tool_execution():
    calls = [tool_call("classify_ticket_category", {"text":"refund charge"}, "1"),
             tool_call("check_refund_eligibility", {"order_id":"A123"}, "2")]
    c = Fake(reply(calls=calls), reply("draft"))
    out = run_agent("refund", c, "m")
    assert [x["name"] for x in out["tool_calls"]] == ["classify_ticket_category", "check_refund_eligibility"]
    assert out["tool_results"][0]["category"] == "billing"
    assert out["tool_results"][1]["eligible"] is True
def test_safety_warning(capsys):
    run_agent("x", Fake(*[reply(calls=[call("A123")]) for _ in range(6)]), "m")
    assert "SAFETY CAP" in capsys.readouterr().out
def test_prompt_output_safety_rules():
    assert "use that returned name" in SYSTEM
    assert "customer_email name may belong" in SYSTEM
    assert "billing will review" in SYSTEM
    assert "refund status needs verification" in SYSTEM
    assert "Never invent refund timelines" in SYSTEM
    assert "wrong-item complaints" in SYSTEM
    assert "prepaid return label" in SYSTEM
def test_prompt_tool_selection_rules():
    assert "wrong-item" in SYSTEM
    assert "missing-package" in SYSTEM
    assert "refund request with an unknown order ID" in SYSTEM
    assert "duplicate-charge billing disputes" in SYSTEM
def test_policy_prompt_rules():
    assert "Call search_policy_docs before drafting" in SYSTEM
    assert "If search_policy_docs returns no relevant policy chunks" in SYSTEM
    assert "Policy evidence:" in SYSTEM
    assert "Never fabricate citations" in SYSTEM
def test_refund_customer_detail_prompt_rules():
    assert "For policy questions" in SYSTEM
    assert "acknowledge those details" in SYSTEM
    assert "which policy conditions appear" in SYSTEM
    assert "which remain unverified" in SYSTEM
    assert "acknowledge those details" in SYSTEM
    assert "which refund conditions appear to be met" in SYSTEM
    assert "which remain unverified" in SYSTEM
    assert "30-calendar-day review window" in SYSTEM
    assert "unused, unopened, original-packaging" in SYSTEM
    assert "Do not confirm final refund eligibility" in SYSTEM
    assert "Ask for the order ID" in SYSTEM
    assert "Never claim that an unverified condition is confirmed" in SYSTEM
def test_order_detail_prompt_rules():
    assert "include the relevant returned order details" in SYSTEM
    assert "expected delivery date" in SYSTEM
    assert "tracking number" in SYSTEM
def test_shipping_reply_includes_lookup_order_details():
    calls = [tool_call("lookup_order_status", {"order_id": "B456"}, "1")]
    c = Fake(reply(calls=calls),
             reply("Customer reply:\nYour order is being reviewed."))
    out = run_agent("Where is order B456?", c, "m")
    answer = out["final_answer"]
    assert "Order details:" in answer
    assert "Status: Delivered" in answer
    assert "Product: Mechanical Keyboard" in answer
    assert "Expected delivery: 2026-12-18" in answer
    assert "Tracking number: TP-10002" in answer
def test_order_details_stay_before_policy_evidence():
    calls = [tool_call("lookup_order_status", {"order_id": "B456"}, "1")]
    c = Fake(reply(calls=calls),
             reply("Customer reply:\nYour order is being reviewed.\n\n"
                   "Policy evidence:\n- shipping_policy.txt, chunk 1/1: delivery evidence"))
    out = run_agent("Where is order B456?", c, "m")
    answer = out["final_answer"]
    assert answer.index("Order details:") < answer.index("Policy evidence:")
    assert "Status: Delivered" in answer
    assert "shipping_policy.txt" in answer
def test_policy_retrieval_before_drafting(monkeypatch):
    monkeypatch.setitem(app_agent.TOOLS, "search_policy_docs", lambda query, top_k=3:
                        {"query": query, "top_k": top_k, "results": [{
                            "source": "refund_policy.txt", "chunk_index": 1,
                            "chunk_count": 3, "text": "refund evidence", "similarity": 0.9
                        }], "message": "Relevant policy chunks found."})
    search = tool_call("search_policy_docs",
                       {"query": "refund 30 day unopened", "top_k": 3}, "1")
    c = Fake(reply(calls=[search]), reply("Customer reply:\n...\n\nPolicy evidence:\n- refund_policy.txt, chunk 1/3"))
    out = run_agent("Can I get a refund?", c, "m")
    assert [x["name"] for x in out["tool_calls"]] == ["search_policy_docs"]
    assert out["final_answer"].startswith("Customer reply:")
def test_unknown_policy_cannot_confirm(monkeypatch):
    monkeypatch.setitem(app_agent.TOOLS, "search_policy_docs", lambda query, top_k=3:
                        {"query": query, "top_k": top_k, "results": [],
                         "message": "No relevant policy chunks found."})
    search = tool_call("search_policy_docs", {"query": "purple warranty"}, "1")
    c = Fake(reply(calls=[search]), reply("A purple warranty is 99 days."))
    out = run_agent("What is the purple warranty policy?", c, "m")
    assert "cannot confirm" in out["final_answer"]
    assert "will not" in out["final_answer"]
    assert "99 days" not in out["final_answer"]
    assert "purple warranty" not in out["final_answer"]
def test_refund_details_and_policy_evidence_reach_final_model(monkeypatch):
    monkeypatch.setitem(app_agent.TOOLS, "search_policy_docs", lambda query, top_k=3:
                        {"query": query, "top_k": top_k, "results": [{
                            "source": "refund_policy.txt", "chunk_index": 1,
                            "chunk_count": 2,
                            "text": "Refund requests are reviewed within 30 calendar days. "
                                    "The item must be unused, unopened, and in original packaging.",
                            "similarity": 0.9
                        }], "message": "Relevant policy chunks found."})
    search = tool_call("search_policy_docs",
                       {"query": "refund 30 day unopened original packaging", "top_k": 3}, "1")
    customer_details = ("I received it 10 days ago. The item is unused and unopened, "
                        "but I am not sure about original packaging.")
    c = Fake(reply(calls=[search]),
             reply("Customer reply:\nYou mentioned it arrived 10 days ago, the item is unused "
                   "and unopened, and original packaging remains unverified. The 30-calendar-day "
                   "review window appears to be met, but final eligibility remains unverified "
                   "because I need your order ID.\n\nPolicy evidence:\n"
                   "- refund_policy.txt, chunk 1/2: refund evidence"))
    out = run_agent(customer_details, c, "m")
    final_request = c.seen[1]["messages"]
    assert customer_details in final_request[1]["content"]
    tool_content = json.loads(final_request[-1]["content"])
    assert tool_content["results"][0]["source"] == "refund_policy.txt"
    assert "30 calendar days" in tool_content["results"][0]["text"]
    assert "unused" in tool_content["results"][0]["text"]
    assert "original packaging" in tool_content["results"][0]["text"]
    assert "original packaging remains unverified" in out["final_answer"]
    assert "final eligibility remains unverified" in out["final_answer"]
    assert "refund_policy.txt" in out["final_answer"]
def test_policy_evidence_preserves_source_filename(monkeypatch):
    monkeypatch.setitem(app_agent.TOOLS, "search_policy_docs", lambda query, top_k=3:
                        {"query": query, "top_k": top_k, "results": [{
                            "source": "refund_policy.txt", "chunk_index": 1,
                            "chunk_count": 2, "text": "refund evidence", "similarity": 0.9
                        }], "message": "Relevant policy chunks found."})
    search = tool_call("search_policy_docs", {"query": "refund policy"}, "1")
    c = Fake(reply(calls=[search]), reply("Customer reply:\nRefund reply.\n\n"
                                          "Policy evidence:\n- refund_policy.txt, chunk 1/2: refund evidence"))
    out = run_agent("Can I get a refund?", c, "m")
    assert out["policy_evidence"][0]["source"] == "refund_policy.txt"
    assert "refund_policy.txt" in out["final_answer"]
def test_refund_not_received_classification_only_rule():
    assert "For refund-not-received or refund-status requests, call classification only." in SYSTEM
    assert "Do not call lookup_order_status or check_refund_eligibility." in SYSTEM
    assert "Never claim that refund status was checked." in SYSTEM
def test_exact_output_safety_cases():
    assert "No escalation tool exists" in SYSTEM or "No available tool verifies" in SYSTEM
    assert "fulfillment-team action" in SYSTEM
    assert "product-team forwarding" in SYSTEM
    assert "appropriate support channel" in SYSTEM
    assert "Do not promise or imply that an address change can be made or forwarded." in SYSTEM
    assert "simply acknowledge the feedback" in SYSTEM
    assert "appropriate account/privacy process" in SYSTEM
    assert "Do not claim that deletion was forwarded or that deletion will happen." in SYSTEM
def test_refund_not_received_executes_classification_only():
    calls = [tool_call("classify_ticket_category",
                       {"text": "Refund not received for order F303"}, "1")]
    c = Fake(reply(calls=calls), reply("draft"))
    out = run_agent("Refund not received for order F303", c, "m")
    assert [x["name"] for x in out["tool_calls"]] == ["classify_ticket_category"]
    assert all(x["name"] not in {"lookup_order_status", "check_refund_eligibility"}
               for x in out["tool_calls"])
def test_rate_limit_retry_with_exponential_backoff():
    sleeps = []
    class RetryClient:
        def __init__(self):
            self.attempts = 0
            self.chat = NS(completions=self)
        def create(self, **kwargs):
            self.attempts += 1
            if self.attempts < 3:
                raise rate_error()
            return reply("ok")
    client = RetryClient()
    result = create_chat_completion(client, model="m", messages=[], tools=[],
                                    tool_choice="auto", sleep_fn=sleeps.append)
    assert result.choices[0].message.content == "ok"
    assert client.attempts == 3
    assert sleeps == [1, 2]
def test_rate_limit_retry_after_header():
    sleeps = []
    class RetryClient:
        def __init__(self):
            self.attempts = 0
            self.chat = NS(completions=self)
        def create(self, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                raise rate_error(headers={"retry-after": "7"})
            return reply("ok")
    client = RetryClient()
    create_chat_completion(client, model="m", messages=[], tools=[],
                           tool_choice="auto", sleep_fn=sleeps.append)
    assert sleeps == [7]
def test_daily_quota_stops_immediately():
    sleeps = []
    class QuotaClient:
        def __init__(self):
            self.attempts = 0
            self.chat = NS(completions=self)
        def create(self, **kwargs):
            self.attempts += 1
            raise rate_error("Rate limit reached for requests per day (RPD): Limit 100")
    client = QuotaClient()
    with pytest.raises(DailyQuotaError, match="daily API quota is exhausted"):
        create_chat_completion(client, model="m", messages=[], tools=[],
                               tool_choice="auto", sleep_fn=sleeps.append)
    assert client.attempts == 1
    assert sleeps == []
def test_rate_limit_max_retries():
    sleeps = []
    class LimitedClient:
        def __init__(self):
            self.attempts = 0
            self.chat = NS(completions=self)
        def create(self, **kwargs):
            self.attempts += 1
            raise rate_error()
    client = LimitedClient()
    with pytest.raises(groq.RateLimitError):
        create_chat_completion(client, model="m", messages=[], tools=[],
                               tool_choice="auto", sleep_fn=sleeps.append)
    assert client.attempts == 4
    assert sleeps == [1, 2, 4]
def test_rate_limit_kind_daily_rpm_tpm_and_unknown():
    daily = rate_error("requests per day (RPD): Limit 100, Used 100")
    rpm = rate_error("requests per minute (RPM): Limit 30")
    tpm = rate_error("tokens per minute (TPM): Limit 6000")
    unknown = rate_error("temporary rate limit")
    assert rate_limit_kind(daily) == "daily"
    assert rate_limit_kind(rpm) == "rpm"
    assert rate_limit_kind(tpm) == "tpm"
    assert rate_limit_kind(unknown) == "unknown"

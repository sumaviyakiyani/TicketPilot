import json
import logging
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import groq
from .tools import TOOLS, TOOL_SCHEMAS
SYSTEM = """You are TicketPilot, a multi-tool customer support triage agent.
Your role is to classify a support ticket, gather relevant context with tools, and draft a helpful customer reply.

Tool usage:
- Call classify_ticket_category for every ticket before drafting a reply.
- Call lookup_order_status when an order ID is present for order-status, tracking, delivery, missing-package,
  wrong-item, address-change, or other order-related shipping questions.
- Call check_refund_eligibility only for an explicit refund/return eligibility question, or a general refund request
  with an order ID where the request is not a duplicate-charge billing dispute and not refund-status follow-up.
- Do not use check_refund_eligibility for duplicate-charge billing disputes, refund status,
  refund-not-received, wrong-item complaints, or general shipping questions.
- For refund-not-received or refund-status requests, call classification only.
  Do not call lookup_order_status or check_refund_eligibility.
- For a refund request with an unknown order ID, call classification and check_refund_eligibility before drafting.
- For an explicit refund-eligibility request with an order ID, call both classify_ticket_category and
  check_refund_eligibility before drafting.
- You may call multiple tools in one round. Continue tool rounds until you have enough relevant context.
- Call search_policy_docs before drafting any reply involving a refund, shipping deadline, cancellation,
  return, escalation, or other company policy rule. Use the retrieved chunks as policy context.
- If search_policy_docs returns no relevant policy chunks, explicitly say the requested policy cannot be
  confirmed from the available knowledge base. Do not invent a rule, deadline, condition, promise, or citation.
- For policy questions, when the customer provides timing, condition, packaging, shipping, cancellation,
  or other policy-relevant details, acknowledge those details and explain which policy conditions appear
  to be met and which remain unverified. Use only policy rules returned by search_policy_docs.
- For refund questions, apply the same acknowledgment to delivery timing, item condition, packaging, and
  other refund-relevant details. Explain which refund conditions appear to be met and which remain unverified.
- A refund reply must mention the 30-calendar-day review window and the unused, unopened, original-packaging
  conditions when those rules are present in retrieved refund policy evidence.
- Do not confirm final refund eligibility from customer statements alone. A final eligibility decision requires
  the appropriate order check, and the customer must provide an order ID when one is needed.
- Ask for the order ID when a refund question needs order-specific verification and none was provided.
- Never claim that an unverified condition is confirmed. Say it appears to be met only when the customer
  explicitly provided the fact, and say it remains unverified when the fact is missing or not checked.

Boundaries:
- Never invent order facts, refund decisions, tracking details, or customer information.
- Never invent policy conditions or deadlines. If a policy detail is not in retrieved evidence, say that
  the policy cannot be confirmed instead of supplying a rule.
- Use only tool results. If an order ID is missing, ask the customer for it before making an order-specific claim.
- When lookup_order_status returns customer_name, use that returned name for an order-related reply.
  The customer_email name may belong to the ticket requester and may differ from the order owner.
- Never use a ticket email name as the order owner when lookup_order_status returned a different customer_name.
- When lookup_order_status returns an order, include the relevant returned order details in the customer
  reply: status, product, expected delivery date, and tracking number when available. Do not invent a
  missing tracking number or delivery date. Use "not assigned" only when the tool returned no tracking number.
- For unknown orders, explain that the order could not be found and ask the customer to verify the ID.
- For a duplicate charge or billing dispute, classify it as billing, explain that billing will review the
  duplicate charge, and never promise that a refund has been or will be processed.
- A refund eligibility tool result verifies only fake return eligibility. It does not verify a duplicate charge,
  refund status, or whether a refund has been processed.
- For refund-not-received or refund-status requests, say the refund status needs verification.
  Never invent refund timelines, case creation, finance/payment-team actions, or that a case was opened.
- Never claim that refund status was checked. No available tool checks refund status.
- Do not promise a refund; say eligibility is based on the fake policy check and a human agent must confirm.
- Never say you created a case, flagged a team, contacted a team, or started a refund unless a tool result
  explicitly verified that action. No available tool verifies those actions.
- Never claim escalation, investigation, team contact, team forwarding, fulfillment-team action,
  product-team forwarding, or any completed action unless a tool result explicitly verified it.
  No available tool verifies these actions.
- Never promise a replacement, prepaid return label, address change, refund, or other resolution action
  unless a tool result explicitly verified that action. No available tool verifies these actions.
- For an address-change request, use lookup_order_status to check the order status. If it is Pending,
  explain that the order is Pending and the customer should contact the appropriate support channel
  for confirmation. Do not promise or imply that an address change can be made or forwarded.
- For product feedback or a feature suggestion, simply acknowledge the feedback. Do not claim that the
  suggestion was or will be forwarded to the product team.
- For account deletion or privacy requests, explain that the request needs to be handled through the
  appropriate account/privacy process. Do not claim that deletion was forwarded or that deletion will happen.
- Decline unrelated requests briefly and professionally.
- Draft a concise, empathetic customer reply in plain text. Do not expose tool schemas or internal reasoning.
- For policy-grounded replies, use this final format:
  "Customer reply:\n<concise customer-facing reply>\n\nPolicy evidence:\n- <source filename>, chunk <n>/<count>: <relevant chunk>"
- Keep the customer reply and policy evidence clearly separate. Include source filenames and relevant retrieved
  chunks in policy evidence. Never fabricate citations. If policy evidence is absent, do not invent a citation.
- The customer reply may cite the policy source filename, but the policy evidence section must contain the
  actual retrieved source filename and chunk information."""
MAX_ROUNDS = 5
MAX_RATE_LIMIT_RETRIES = 3
logger = logging.getLogger(__name__)

class DailyQuotaError(Exception):
    pass

def log(label, data):
    print(f"\n--- {label} ---\n{json.dumps(data, indent=2, default=str)}", flush=True)

def execute(name, raw):
    if name not in TOOLS:
        return {}, {"error": "Unknown tool"}
    try:
        args = json.loads(raw)
        if not isinstance(args, dict):
            raise ValueError
        schemas = {s["function"]["name"]: s["function"]["parameters"] for s in TOOL_SCHEMAS}
        schema = schemas.get(name)
        properties = schema.get("properties", {}) if schema else {}
        required = set(schema.get("required", [])) if schema else set()
        if not required.issubset(args) or set(args) - set(properties):
            raise ValueError
        for key, value in args.items():
            kind = properties[key].get("type")
            if kind == "string" and not isinstance(value, str):
                raise ValueError
            if kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
                raise ValueError
    except (ValueError, TypeError):
        return {}, {"error": "Malformed arguments"}
    return args, TOOLS[name](**args)

def _order_detail_lines(calls):
    for call in calls:
        if call["name"] != "lookup_order_status":
            continue
        result = call["result"]
        if not result.get("found"):
            continue
        details = [
            ("Order ID", result.get("order_id")),
            ("Status", result.get("status")),
            ("Product", result.get("product")),
            ("Expected delivery", result.get("expected_delivery")),
            ("Tracking number", result.get("tracking_number") or "not assigned"),
        ]
        return [(label, str(value)) for label, value in details if value]
    return []

def _with_order_details(answer, calls):
    details = _order_detail_lines(calls)
    if not details:
        return answer
    missing = [(label, value) for label, value in details if value not in answer]
    if not missing:
        return answer
    detail_text = "\n".join(f"- {label}: {value}" for label, value in missing)
    order_section = f"\n\nOrder details:\n{detail_text}"
    marker = "\n\nPolicy evidence:"
    if marker in answer:
        return answer.replace(marker, f"{order_section}{marker}", 1)
    return f"{answer}{order_section}"

def _error_text(error):
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        return " ".join(str(value) for value in body.values())
    return f"{error} {body or ''}"

def _is_daily_quota(error):
    text = _error_text(error).lower()
    return ("requests per day" in text or "rpd" in text or
            ("daily" in text and "quota" in text))

def rate_limit_kind(error):
    text = _error_text(error).lower()
    if _is_daily_quota(error):
        return "daily"
    if "tokens per minute" in text or "tpm" in text:
        return "tpm"
    if "requests per minute" in text or "rpm" in text:
        return "rpm"
    return "unknown"

def _retry_after_seconds(error):
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers:
        retry_ms = headers.get("retry-after-ms")
        if retry_ms:
            try:
                return max(0.0, float(retry_ms) / 1000)
            except ValueError:
                pass
        retry_after = headers.get("retry-after")
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                try:
                    retry_date = parsedate_to_datetime(retry_after)
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=timezone.utc)
                    return max(0.0, (retry_date - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError):
                    pass
    text = _error_text(error)
    match = re.search(r"try again in\s+(?:(\d+)m)?(\d+(?:\.\d+)?)s", text, re.I)
    if match:
        minutes = float(match.group(1) or 0)
        seconds = float(match.group(2))
        return minutes * 60 + seconds
    match = re.search(r"retry in\s+(\d+(?:\.\d+)?)\s*(?:seconds?|s)", text, re.I)
    if match:
        return float(match.group(1))
    return None

def create_chat_completion(client, *, model, messages, tools, tool_choice,
                           max_retries=MAX_RATE_LIMIT_RETRIES, sleep_fn=None):
    sleep = sleep_fn or time.sleep
    for attempt in range(max_retries + 1):
        try:
            return client.chat.completions.create(
                model=model, messages=messages, tools=tools, tool_choice=tool_choice)
        except groq.RateLimitError as error:
            if _is_daily_quota(error):
                raise DailyQuotaError(
                    "Groq daily API quota is exhausted. The batch stopped safely. "
                    "Wait for the daily quota reset or use a higher-tier Groq plan.") from error
            if attempt >= max_retries:
                raise
            retry_after = _retry_after_seconds(error)
            delay = retry_after if retry_after is not None else 2 ** attempt
            logger.warning(
                "Groq HTTP 429; retry %s/%s in %.2f seconds",
                attempt + 1, max_retries, delay)
            sleep(delay)

def run_agent(message, client, model):
    messages = [{"role":"system","content":SYSTEM},{"role":"user","content":message}]
    calls = []
    for turn in range(MAX_ROUNDS + 1):
        res = create_chat_completion(
            client, model=model, messages=messages, tools=TOOL_SCHEMAS,
            tool_choice="auto" if turn < MAX_ROUNDS else "none")
        log("RAW LLM RESPONSE", res.model_dump())
        msg = res.choices[0].message
        if not msg.tool_calls:
            answer = msg.content or "I couldn't produce an answer. Please try again."
            search_empty = any(
                c["name"] == "search_policy_docs" and not c["result"].get("results")
                for c in calls)
            if search_empty:
                answer = ("I cannot confirm that policy from the available knowledge base. "
                          "The requested policy is not present in the policy documents, so I will not "
                          "invent a rule, deadline, condition, promise, or citation.")
            answer = _with_order_details(answer, calls)
            log("FINAL ANSWER", answer)
            return {"final_answer": answer, "tool_calls": calls,
                    "tool_results": [c["result"] for c in calls],
                    "policy_evidence": [
                        item for c in calls if c["name"] == "search_policy_docs"
                        for item in c["result"].get("results", [])],
                    "model": model}
        if turn >= MAX_ROUNDS:
            warning = "Tool-call safety cap reached after 5 rounds; stopping safely."
            logger.warning(warning)
            log("SAFETY CAP", warning)
            return {"final_answer": "I reached the tool-use safety limit. Please retry with a shorter request.",
                    "tool_calls": calls, "tool_results": [c["result"] for c in calls],
                    "policy_evidence": [], "model": model, "safety_cap_reached": True}
        messages.append({"role":"assistant","content":msg.content or "","tool_calls":[
            {"id":t.id,"type":"function","function":{"name":t.function.name,"arguments":t.function.arguments}} for t in msg.tool_calls]})
        for t in msg.tool_calls:
            args, result = execute(t.function.name, t.function.arguments)
            log("TOOL EXECUTED", {"name":t.function.name,"arguments":args,"result":result})
            tool_msg = {"role":"tool","tool_call_id":t.id,"content":json.dumps(result)}
            log("SENT BACK TO LLM", tool_msg)
            messages.append(tool_msg)
            calls.append({"name":t.function.name,"arguments":args,"result":result,
                          "status":"error" if "error" in result else "success"})
    warning = "Tool-call safety cap reached after 5 rounds; stopping safely."
    logger.warning(warning)
    log("SAFETY CAP", warning)
    return {"final_answer": "I reached the tool-use safety limit. Please retry with a shorter request.",
            "tool_calls": calls, "tool_results": [c["result"] for c in calls],
            "policy_evidence": [], "model": model, "safety_cap_reached": True}

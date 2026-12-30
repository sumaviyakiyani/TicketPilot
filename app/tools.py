from datetime import date
from .database import ORDERS, REFUND_ORDERS
def lookup_order_status(order_id: str) -> dict:
    key = order_id.strip().upper() if isinstance(order_id, str) else ""
    if not key or len(key) > 20 or not key.isalnum():
        return {"found": False, "order_id": key[:20], "message": "Invalid order ID"}
    if key not in ORDERS:
        return {"found": False, "order_id": key, "message": "Order not found"}
    return {"found": True, **ORDERS[key]}

def classify_ticket_category(text: str) -> dict:
    if not isinstance(text, str):
        return {"category": "other", "matched_keywords": [], "reason": "Text was not a string"}
    normalized = text.lower()
    rules = {
        "billing": ["refund", "charged", "charge", "payment", "invoice", "tax", "duplicate", "billing"],
        "shipping": ["where is", "track", "tracking", "delivery", "delivered", "shipping", "shipped",
                     "address", "missing", "wrong item", "package", "arrival"],
        "bug": ["crash", "error", "bug", "broken", "not loading", "login", "log in", "freeze",
                "frozen", "fail", "failure", "app"],
    }
    for category in ("billing", "shipping", "bug"):
        matches = [keyword for keyword in rules[category] if keyword in normalized]
        if matches:
            return {"category": category, "matched_keywords": matches,
                    "reason": f"Matched {category} keyword(s): {', '.join(matches)}"}
    return {"category": "other", "matched_keywords": [],
            "reason": "No billing, shipping, or bug keywords matched"}

def check_refund_eligibility(order_id: str) -> dict:
    key = order_id.strip().upper() if isinstance(order_id, str) else ""
    if not key:
        return {"eligible": False, "order_id": key, "reason": "No order ID was provided"}
    order = REFUND_ORDERS.get(key)
    if not order:
        return {"eligible": False, "order_id": key,
                "reason": "Unknown order ID; refund eligibility cannot be checked"}
    if order["status"] != "Delivered":
        return {"eligible": False, "order_id": key,
                "reason": f"Order is {order['status']}, not delivered; it is not yet eligible for a return refund"}
    delivered = date.fromisoformat(order["delivered_on"])
    age = (date(2026, 12, 30) - delivered).days
    if age > order["days_return_window"]:
        return {"eligible": False, "order_id": key,
                "reason": f"Delivered {age} days ago, beyond the {order['days_return_window']}-day return window"}
    if order["opened"]:
        return {"eligible": False, "order_id": key,
                "reason": "The item is marked opened, so it does not meet the unopened-item return rule"}
    return {"eligible": True, "order_id": key,
            "reason": f"Delivered {age} days ago, within the {order['days_return_window']}-day window, and marked {order['condition']}"}

LOOKUP_SCHEMA = {"type":"function","function":{"name":"lookup_order_status",
 "description":"Look up the current shipping status, customer_name, product, delivery details, and tracking details for an order using its unique order ID. Use for order-related shipping questions, wrong-item complaints, missing-package complaints, address changes, and status/tracking questions.",
 "parameters":{"type":"object","properties":{"order_id":{"type":"string","description":"Unique order ID, such as A123"}},
              "required":["order_id"],"additionalProperties":False}}}
CLASSIFY_SCHEMA = {"type":"function","function":{"name":"classify_ticket_category",
 "description":"Classify support ticket text as billing, shipping, bug, or other using keyword rules. Use it for every support ticket before drafting a reply.",
 "parameters":{"type":"object","properties":{"text":{"type":"string","description":"The ticket subject and body to classify"}},
              "required":["text"],"additionalProperties":False}}}
REFUND_SCHEMA = {"type":"function","function":{"name":"check_refund_eligibility",
 "description":"Check fake order refund eligibility for a specific order ID. Use only when the customer explicitly asks whether a refund or return is eligible. Do not use for refund status, refund-not-received, wrong-item complaints, or general shipping questions; report the returned reason.",
 "parameters":{"type":"object","properties":{"order_id":{"type":"string","description":"Unique order ID to check"}},
              "required":["order_id"],"additionalProperties":False}}}
TOOL_SCHEMAS = [LOOKUP_SCHEMA, CLASSIFY_SCHEMA, REFUND_SCHEMA]
TOOL_SCHEMA = LOOKUP_SCHEMA
TOOLS = {"lookup_order_status": lookup_order_status, "classify_ticket_category": classify_ticket_category,
         "check_refund_eligibility": check_refund_eligibility}

from .database import ORDERS
def lookup_order_status(order_id: str) -> dict:
    key = order_id.strip().upper() if isinstance(order_id, str) else ""
    if not key or len(key) > 20 or not key.isalnum():
        return {"found": False, "order_id": key[:20], "message": "Invalid order ID"}
    if key not in ORDERS:
        return {"found": False, "order_id": key, "message": "Order not found"}
    return {"found": True, **ORDERS[key]}
TOOL_SCHEMA = {"type":"function","function":{"name":"lookup_order_status",
 "description":"Look up the current shipping status and details of an order using its unique order ID.",
 "parameters":{"type":"object","properties":{"order_id":{"type":"string"}},"required":["order_id"],"additionalProperties":False}}}
TOOLS = {"lookup_order_status": lookup_order_status}

import pytest
from app.tools import (lookup_order_status as look, classify_ticket_category,
                       check_refund_eligibility, TOOL_SCHEMA, TOOL_SCHEMAS)
from app.database import ORDERS
@pytest.mark.parametrize("oid", list(ORDERS))
def test_all_orders(oid): assert look(oid.lower()) == {"found":True, **ORDERS[oid]}
@pytest.mark.parametrize("bad", ["", "  ", None, "a;b", "XYZ999"])
def test_not_found(bad): assert look(bad)["found"] is False
def test_schema():
    f = TOOL_SCHEMA["function"]
    assert f["name"] == "lookup_order_status" and f["parameters"]["required"] == ["order_id"]
def test_classify():
    assert classify_ticket_category("duplicate charge and refund")["category"] == "billing"
    assert classify_ticket_category("package tracking and delivery")["category"] == "shipping"
    assert classify_ticket_category("app crashes with an error")["category"] == "bug"
    assert classify_ticket_category("add dark mode")["category"] == "other"
def test_refund():
    assert check_refund_eligibility("A123")["eligible"] is True
    assert check_refund_eligibility("B456")["eligible"] is False
    assert "beyond" in check_refund_eligibility("B456")["reason"]
def test_unknown_refund_order():
    result = check_refund_eligibility("Z999")
    assert result["eligible"] is False and "Unknown order ID" in result["reason"]
def test_all_tool_schemas():
    assert {s["function"]["name"] for s in TOOL_SCHEMAS} == {
        "lookup_order_status", "classify_ticket_category", "check_refund_eligibility",
        "search_policy_docs"}
def test_policy_schema():
    policy = next(s for s in TOOL_SCHEMAS if s["function"]["name"] == "search_policy_docs")
    assert policy["function"]["parameters"]["required"] == ["query"]
    assert policy["function"]["parameters"]["properties"]["top_k"]["type"] == "integer"
def test_order_owner_names():
    assert look("C789")["customer_name"] == "Sara Malik"
    assert look("D101")["customer_name"] == "Hamza Ali"

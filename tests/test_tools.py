import pytest
from app.tools import lookup_order_status as look, TOOL_SCHEMA
from app.database import ORDERS
@pytest.mark.parametrize("oid", list(ORDERS))
def test_all_orders(oid): assert look(oid.lower()) == {"found":True, **ORDERS[oid]}
@pytest.mark.parametrize("bad", ["", "  ", None, "a;b", "XYZ999"])
def test_not_found(bad): assert look(bad)["found"] is False
def test_schema():
    f = TOOL_SCHEMA["function"]
    assert f["name"] == "lookup_order_status" and f["parameters"]["required"] == ["order_id"]

_F = ("customer_name","product","status","expected_delivery","tracking_number")
_R = {"A123":("Ayesha Khan","Wireless Headphones","Shipped","2026-12-26","TP-10001"),
 "B456":("Bilal Ahmed","Mechanical Keyboard","Delivered","2026-12-18","TP-10002"),
 "C789":("Sara Malik","Smart Watch","Processing","2026-12-29",None),
 "D101":("Hamza Ali","Laptop Stand","Out for Delivery","2026-12-22","TP-10004"),
 "E202":("Noor Fatima","USB-C Hub","Pending","2027-01-02",None),
 "F303":("Usman Tariq","Webcam","Delivered","2026-12-15","TP-10006")}
ORDERS = {k:{"order_id":k, **dict(zip(_F,v))} for k,v in _R.items()}

# Fictional refund-policy data used only by the Week 2 refund tool.
REFUND_ORDERS = {
    "A123": {"status": "Delivered", "delivered_on": "2026-12-18", "days_return_window": 30,
             "opened": False, "condition": "unopened"},
    "B456": {"status": "Delivered", "delivered_on": "2026-11-01", "days_return_window": 30,
             "opened": False, "condition": "unopened"},
    "C789": {"status": "Processing", "delivered_on": None, "days_return_window": 30,
             "opened": False, "condition": "not delivered"},
    "D101": {"status": "Out for Delivery", "delivered_on": None, "days_return_window": 30,
             "opened": False, "condition": "not delivered"},
    "E202": {"status": "Pending", "delivered_on": None, "days_return_window": 30,
             "opened": False, "condition": "not delivered"},
    "F303": {"status": "Delivered", "delivered_on": "2026-12-15", "days_return_window": 30,
             "opened": False, "condition": "unopened"},
}

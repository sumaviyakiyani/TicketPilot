import groq, httpx
from fastapi.testclient import TestClient
from app import main
api = TestClient(main.app)
def test_get_routes():
    assert api.get("/").status_code == 200
    assert api.get("/health").json()["status"] == "ok"
    assert len(api.get("/orders").json()) == 6
    assert api.get("/orders/a123").json()["order_id"] == "A123"
    assert api.get("/orders/nope").status_code == 404
    assert api.get("/stats").json() == {"total":6,"Delivered":2,"Shipped":1,"Processing":1}
def test_bad_input():
    assert api.post("/chat", json={"message":"  "}).status_code == 422
    assert api.post("/chat", json={"message":"a"*501}).status_code == 422
    assert api.post("/chat", content="{").status_code == 422
def test_missing_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert api.post("/chat", json={"message":"hi"}).status_code == 503
def test_api_failure(monkeypatch):
    def boom(*a): raise groq.APIConnectionError(request=httpx.Request("POST","http://x"))
    monkeypatch.setattr(main, "get_client", lambda: None)
    monkeypatch.setattr(main, "run_agent", boom)
    assert api.post("/chat", json={"message":"hi"}).status_code == 503

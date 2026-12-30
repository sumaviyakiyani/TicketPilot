import groq, httpx
from app.agent import DailyQuotaError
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
def test_triage_daily_quota_message(monkeypatch):
    def quota(*a):
        raise DailyQuotaError("Groq daily API quota is exhausted.")
    monkeypatch.setattr(main, "get_client", lambda: None)
    monkeypatch.setattr(main, "run_all", quota)
    response = api.post("/triage/all")
    assert response.status_code == 429
    assert "daily API quota is exhausted" in response.json()["detail"]
def test_triage_tpm_message(monkeypatch):
    request = httpx.Request("POST", "http://x")
    response = httpx.Response(429, request=request)
    error = groq.RateLimitError(
        "temporary", response=response,
        body={"error": {"message": "tokens per minute (TPM): Limit 6000"}})
    def limited(*a): raise error
    monkeypatch.setattr(main, "get_client", lambda: None)
    monkeypatch.setattr(main, "run_all", limited)
    result = api.post("/triage/all")
    assert result.status_code == 429
    assert "tokens-per-minute" in result.json()["detail"]
def test_triage_rpm_message(monkeypatch):
    request = httpx.Request("POST", "http://x")
    response = httpx.Response(429, request=request)
    error = groq.RateLimitError(
        "temporary", response=response,
        body={"error": {"message": "requests per minute (RPM): Limit 30"}})
    def limited(*a): raise error
    monkeypatch.setattr(main, "get_client", lambda: None)
    monkeypatch.setattr(main, "run_all", limited)
    result = api.post("/triage/all")
    assert result.status_code == 429
    assert "requests-per-minute" in result.json()["detail"]
def test_triage_rpd_fallback_message(monkeypatch):
    request = httpx.Request("POST", "http://x")
    response = httpx.Response(429, request=request)
    error = groq.RateLimitError(
        "temporary", response=response,
        body={"error": {"message": "requests per day (RPD): Limit 100, Used 100"}})
    def limited(*a): raise error
    monkeypatch.setattr(main, "get_client", lambda: None)
    monkeypatch.setattr(main, "run_all", limited)
    result = api.post("/triage/all")
    assert result.status_code == 429
    assert "daily API quota is exhausted" in result.json()["detail"]

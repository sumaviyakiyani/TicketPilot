from collections import Counter
from pathlib import Path
import groq
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from . import config
from .agent import DailyQuotaError, rate_limit_kind, run_agent
from .database import ORDERS
from .week2_runner import load_tickets, run_all

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="TicketPilot")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

class Chat(BaseModel):
    message: str = Field(max_length=500)
    @field_validator("message")
    @classmethod
    def not_blank(cls, v):
        if not v.strip(): raise ValueError("Message is empty")
        return v.strip()

def get_client():
    if not config.api_key():
        raise HTTPException(503, "Groq API key is missing. Add it to .env and restart.")
    return groq.Groq(api_key=config.api_key(), timeout=30, max_retries=0)

@app.get("/")
def home(): return FileResponse(STATIC / "index.html")
@app.get("/health")
def health(): return {"status":"ok","provider_configured":bool(config.api_key()),"model":config.model()}
@app.get("/orders")
def orders(): return list(ORDERS.values())
@app.get("/orders/{order_id}")
def order(order_id: str):
    if order_id.upper() not in ORDERS: raise HTTPException(404, "Order not found")
    return ORDERS[order_id.upper()]
@app.get("/stats")
def stats():
    c = Counter(o["status"] for o in ORDERS.values())
    return {"total":len(ORDERS), **{k:c[k] for k in ("Delivered","Shipped","Processing")}}
@app.post("/chat")
def chat(body: Chat):
    client = get_client()
    try:
        return run_agent(body.message, client, config.model())
    except DailyQuotaError as e:
        raise HTTPException(429, str(e))
    except groq.AuthenticationError:
        raise HTTPException(502, "Groq rejected the API key. Check .env.")
    except groq.RateLimitError as e:
        raise HTTPException(429, rate_limit_message(e))
    except groq.APIConnectionError:
        raise HTTPException(503, "Could not reach Groq. Check your connection.")
    except groq.APIStatusError:
        raise HTTPException(502, "Groq returned a model error. Check GROQ_MODEL or retry.")
    except Exception as e:
        print("Agent error:", type(e).__name__)
        raise HTTPException(500, "The assistant failed. Please retry.")

@app.get("/tickets")
def tickets():
    return load_tickets()

@app.post("/triage/all")
def triage_all():
    client = get_client()
    try:
        return run_all(client, config.model())
    except DailyQuotaError as e:
        raise HTTPException(429, str(e))
    except groq.AuthenticationError:
        raise HTTPException(502, "Groq rejected the API key. Check .env.")
    except groq.RateLimitError as e:
        raise HTTPException(429, rate_limit_message(e))
    except groq.APIConnectionError:
        raise HTTPException(503, "Could not reach Groq. Check your connection.")
    except groq.APIStatusError:
        raise HTTPException(502, "Groq returned a model error. Check GROQ_MODEL or retry.")
    except Exception as e:
        print("Triage error:", type(e).__name__)
        raise HTTPException(500, "Week 2 triage failed. Please retry.")

def rate_limit_message(error):
    kind = rate_limit_kind(error)
    if kind == "daily":
        return ("Groq daily API quota is exhausted. The batch stopped safely. "
                "Wait for the daily quota reset or use a higher-tier Groq plan.")
    if kind == "tpm":
        return ("Groq tokens-per-minute limit was reached after retries. "
                "Wait for the TPM reset, then retry the batch.")
    if kind == "rpm":
        return ("Groq requests-per-minute limit was reached after retries. "
                "Wait for the RPM reset, then retry the batch.")
    return ("Groq rate limit was reached after retries. "
            "Wait a moment, then retry the batch.")

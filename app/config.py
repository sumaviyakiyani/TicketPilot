import os
from dotenv import load_dotenv
load_dotenv()
def api_key(): return os.getenv("GROQ_API_KEY", "").strip()
def model(): return os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"

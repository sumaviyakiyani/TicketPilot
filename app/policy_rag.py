import hashlib
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)
POLICY_DIR = Path(__file__).resolve().parents[1] / "policies"
CACHE_FILE = Path(__file__).parent / "policy_embeddings.json"
EMBEDDING_DIMENSION = 384
MODEL_NAME = "all-MiniLM-L6-v2"
MIN_SIMILARITY = 0.45
_MODEL = None


class EmbeddingModelError(RuntimeError):
    pass


def _preferred_policy_source(query):
    normalized = query.lower()
    refund_terms = ("refund", "money back", "duplicate charge", "charged twice")
    return_terms = ("return item", "return request", "return policy", "return label",
                    "send back", "send it back")
    address_terms = ("address change", "change delivery address", "change shipping address",
                     "before shipment", "before it ships")
    shipping_terms = ("shipping", "delivery estimate", "delivery deadline", "tracking",
                      "where is my order", "package missing", "package lost")
    cancellation_terms = ("cancel", "cancellation")
    escalation_terms = ("escalat", "human specialist", "carrier trace", "safety concern")
    if any(term in normalized for term in escalation_terms):
        return "escalation_policy.txt"
    if any(term in normalized for term in cancellation_terms):
        return "cancellation_policy.txt"
    if any(term in normalized for term in address_terms) or any(
            term in normalized for term in shipping_terms):
        return "shipping_policy.txt"
    if any(term in normalized for term in return_terms):
        return "return_policy.txt"
    if any(term in normalized for term in refund_terms):
        return "refund_policy.txt"
    return None


def chunk_text(text, max_chars=900, overlap=100):
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if max_chars < 1 or overlap < 0 or overlap >= max_chars:
        raise ValueError("max_chars must be positive and overlap must be smaller")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks = []
    current = ""
    for paragraph in paragraphs:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", paragraph) if s.strip()]
        for sentence in sentences:
            if len(current) + len(sentence) + 1 <= max_chars:
                current = f"{current} {sentence}".strip()
                continue
            if current:
                chunks.append(current)
                current = current[-overlap:].strip() if overlap else ""
            while len(sentence) > max_chars:
                chunks.append(sentence[:max_chars].strip())
                sentence = sentence[max_chars - overlap:].strip() if overlap else sentence[max_chars:].strip()
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def get_embedding_model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise EmbeddingModelError(
            "sentence-transformers is required for semantic policy embeddings. "
            "Install requirements.txt, then retry.") from error
    try:
        _MODEL = SentenceTransformer(MODEL_NAME)
    except Exception as error:
        raise EmbeddingModelError(
            f"Could not load {MODEL_NAME}. Check internet/model cache access and retry. "
            f"Original error: {error}") from error
    return _MODEL


def embed_text(text):
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    model = get_embedding_model()
    try:
        vector = model.encode(text, normalize_embeddings=True)
    except Exception as error:
        raise EmbeddingModelError(
            f"Could not encode text with {MODEL_NAME}: {error}") from error
    values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
    if len(values) != EMBEDDING_DIMENSION:
        raise EmbeddingModelError(
            f"{MODEL_NAME} returned {len(values)} dimensions; expected {EMBEDDING_DIMENSION}.")
    vector_values = [float(value) for value in values]
    norm = sum(value * value for value in vector_values) ** 0.5
    if norm == 0:
        raise EmbeddingModelError(f"{MODEL_NAME} returned a zero vector.")
    return [value / norm for value in vector_values]


def cosine_similarity(left, right):
    if len(left) != len(right):
        raise ValueError("vectors must have the same dimension")
    left_norm = sum(value * value for value in left) ** 0.5
    right_norm = sum(value * value for value in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def _load_cache():
    if not CACHE_FILE.exists():
        return {"version": 2, "embeddings": {}}
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if data.get("version") != 2 or not isinstance(data.get("embeddings"), dict):
            raise ValueError("unsupported cache format")
        return data
    except (OSError, json.JSONDecodeError, ValueError) as error:
        logger.warning("Policy embedding cache could not be read; rebuilding: %s", error)
        return {"version": 2, "embeddings": {}}


def _save_cache(cache):
    CACHE_FILE.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


def _embedding_for(chunk, cache):
    key = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
    if key not in cache["embeddings"]:
        cache["embeddings"][key] = embed_text(chunk)
        _save_cache(cache)
    return cache["embeddings"][key]


def build_policy_index():
    cache = _load_cache()
    index = []
    for path in sorted(POLICY_DIR.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        chunks = chunk_text(text)
        for chunk_index, chunk in enumerate(chunks, start=1):
            index.append({
                "source": path.name,
                "chunk_index": chunk_index,
                "chunk_count": len(chunks),
                "text": chunk,
                "embedding": _embedding_for(chunk, cache),
            })
    return index


def search_policy_docs(query: str, top_k: int = 3):
    if not isinstance(query, str) or not query.strip():
        return {"query": query if isinstance(query, str) else "", "top_k": top_k,
                "results": [], "message": "A non-empty policy query is required."}
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        return {"query": query, "top_k": top_k, "results": [],
                "message": "top_k must be a positive integer."}
    query_embedding = embed_text(query)
    preferred_source = _preferred_policy_source(query)
    scored = []
    for item in build_policy_index():
        similarity = cosine_similarity(query_embedding, item["embedding"])
        if similarity >= MIN_SIMILARITY and (
                preferred_source is None or item["source"] == preferred_source):
            scored.append({
                "source": item["source"],
                "chunk_index": item["chunk_index"],
                "chunk_count": item["chunk_count"],
                "text": item["text"],
                "similarity": round(similarity, 4),
            })
    scored.sort(key=lambda result: result["similarity"], reverse=True)
    results = scored[:top_k]
    return {"query": query.strip(), "top_k": top_k, "results": results,
            "message": "Relevant policy chunks found." if results
            else "No relevant policy chunks found in the knowledge base."}

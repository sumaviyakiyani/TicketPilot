import hashlib
import json
import math
import pytest
from app import policy_rag


def test_chunk_text():
    text = "First sentence is clear. Second sentence follows.\n\nThird paragraph sentence."
    chunks = policy_rag.chunk_text(text, max_chars=55, overlap=10)
    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)
    assert "First sentence" in chunks[0]


def test_semantic_embedding_dimensions_and_normalization(monkeypatch):
    class FakeModel:
        def encode(self, text, normalize_embeddings):
            assert normalize_embeddings is True
            vector = [0.0] * 384
            vector[0] = 3.0
            vector[1] = 4.0
            return vector

    monkeypatch.setattr(policy_rag, "_MODEL", FakeModel())
    vector = policy_rag.embed_text("refund policy")
    assert len(vector) == 384
    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)
    assert vector[0] == pytest.approx(0.6)
    assert vector[1] == pytest.approx(0.8)


def test_embedding_model_loaded_once(monkeypatch):
    class FakeModel:
        calls = 0
        def encode(self, text, normalize_embeddings):
            self.calls += 1
            return [1.0] + [0.0] * 383
    model = FakeModel()
    monkeypatch.setattr(policy_rag, "_MODEL", model)
    assert policy_rag.get_embedding_model() is model
    assert policy_rag.get_embedding_model() is model
    assert model.calls == 0


def test_embedding_cache_reuse(monkeypatch, tmp_path):
    chunk = "refund policy 30 days"
    key = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({
        "version": 2,
        "embeddings": {key: [0.25, 0.75]},
    }), encoding="utf-8")
    monkeypatch.setattr(policy_rag, "CACHE_FILE", cache_file)
    monkeypatch.setattr(policy_rag, "embed_text",
                        lambda text: pytest.fail("cached embedding was regenerated"))
    assert policy_rag._embedding_for(chunk, json.loads(cache_file.read_text())) == [0.25, 0.75]


def test_cache_invalidation_when_text_changes(monkeypatch, tmp_path):
    old_chunk = "refund policy 30 days"
    new_chunk = "refund policy 45 days"
    old_key = hashlib.sha256(old_chunk.encode("utf-8")).hexdigest()
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({
        "version": 2,
        "embeddings": {old_key: [1.0] + [0.0] * 383},
    }), encoding="utf-8")
    monkeypatch.setattr(policy_rag, "CACHE_FILE", cache_file)
    generated = []
    monkeypatch.setattr(policy_rag, "embed_text",
                        lambda text: generated.append(text) or [0.0, 1.0] + [0.0] * 382)
    cache = json.loads(cache_file.read_text())
    result = policy_rag._embedding_for(new_chunk, cache)
    assert generated == [new_chunk]
    assert hashlib.sha256(new_chunk.encode("utf-8")).hexdigest() in cache["embeddings"]
    assert result[1] == 1.0


def test_cosine_similarity():
    assert policy_rag.cosine_similarity([1, 0], [1, 0]) == pytest.approx(1)
    assert policy_rag.cosine_similarity([1, 0], [0, 1]) == pytest.approx(0)
    with pytest.raises(ValueError):
        policy_rag.cosine_similarity([1], [1, 2])


def _index():
    vectors = {
        "refund": [1.0, 0.0, 0.0, 0.0, 0.0],
        "shipping": [0.0, 1.0, 0.0, 0.0, 0.0],
        "return": [0.0, 0.0, 1.0, 0.0, 0.0],
        "cancellation": [0.0, 0.0, 0.0, 1.0, 0.0],
        "escalation": [0.0, 0.0, 0.0, 0.0, 1.0],
    }
    return [
        {"source": "refund_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "refund", "embedding": vectors["refund"]},
        {"source": "shipping_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "shipping", "embedding": vectors["shipping"]},
        {"source": "return_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "return", "embedding": vectors["return"]},
        {"source": "cancellation_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "cancellation", "embedding": vectors["cancellation"]},
        {"source": "escalation_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "escalation", "embedding": vectors["escalation"]},
    ]


def _query_vector(query):
    category = {"refund": 0, "shipping": 1, "address": 1, "return": 2,
                "cancellation": 3, "escalation": 4}[query]
    vector = [0.0] * 5
    vector[category] = 1.0
    return vector


@pytest.mark.parametrize("query,source", [
    ("refund", "refund_policy.txt"),
    ("shipping", "shipping_policy.txt"),
    ("address", "shipping_policy.txt"),
    ("return", "return_policy.txt"),
    ("cancellation", "cancellation_policy.txt"),
    ("escalation", "escalation_policy.txt"),
])
def test_policy_retrieval_prioritizes_correct_source(monkeypatch, query, source):
    monkeypatch.setattr(policy_rag, "build_policy_index", _index)
    monkeypatch.setattr(policy_rag, "embed_text", lambda text: _query_vector(text))
    result = policy_rag.search_policy_docs(query, top_k=3)
    assert result["results"][0]["source"] == source
    assert result["results"][0]["chunk_index"] == 1
    assert result["results"][0]["chunk_count"] == 1
    assert result["results"][0]["similarity"] == pytest.approx(1.0)


def test_refund_query_excludes_unrelated_return_chunk(monkeypatch):
    monkeypatch.setattr(policy_rag, "build_policy_index", lambda: [
        {"source": "refund_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "refund", "embedding": [1.0, 0.0]},
        {"source": "return_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "return", "embedding": [0.99, 0.01]},
    ])
    monkeypatch.setattr(policy_rag, "embed_text", lambda text: [1.0, 0.0])
    result = policy_rag.search_policy_docs("refund 30 day unopened", top_k=3)
    assert [item["source"] for item in result["results"]] == ["refund_policy.txt"]


def test_address_change_query_returns_only_shipping(monkeypatch):
    monkeypatch.setattr(policy_rag, "build_policy_index", lambda: [
        {"source": "shipping_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "shipping address", "embedding": [1.0, 0.0]},
        {"source": "return_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "return", "embedding": [0.99, 0.01]},
        {"source": "refund_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "refund", "embedding": [0.99, 0.01]},
    ])
    monkeypatch.setattr(policy_rag, "embed_text", lambda text: [1.0, 0.0])
    result = policy_rag.search_policy_docs("change delivery address before shipment", top_k=3)
    assert [item["source"] for item in result["results"]] == ["shipping_policy.txt"]


def test_irrelevant_policy_filtering(monkeypatch):
    monkeypatch.setattr(policy_rag, "build_policy_index", lambda: [
        {"source": "refund_policy.txt", "chunk_index": 1, "chunk_count": 1,
         "text": "refund", "embedding": [1.0, 0.0]},
    ])
    monkeypatch.setattr(policy_rag, "embed_text", lambda text: [0.0, 1.0])
    result = policy_rag.search_policy_docs("unknown", top_k=3)
    assert result["results"] == []
    assert "No relevant" in result["message"]


def test_unknown_policy_is_empty(monkeypatch):
    monkeypatch.setattr(policy_rag, "build_policy_index", _index)
    monkeypatch.setattr(policy_rag, "embed_text", lambda text: [0.0] * 5)
    result = policy_rag.search_policy_docs("purple warranty 99 days", top_k=3)
    assert result["results"] == []

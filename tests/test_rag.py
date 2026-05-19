from __future__ import annotations

from types import SimpleNamespace

from app.rag import BidRAGStore


class FakeEmbeddings:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, *, model: str, input: str, dimensions: int):  # type: ignore[no-untyped-def]
        self.calls.append({"model": model, "input": input, "dimensions": dimensions})
        return SimpleNamespace(data=[SimpleNamespace(embedding=[1.0, 0.0, 0.0])])


class FakeOpenAI:
    def __init__(self) -> None:
        self.embeddings = FakeEmbeddings()


def test_retrieve_skips_embedding_when_corpus_too_small(tmp_path) -> None:
    client = FakeOpenAI()
    store = BidRAGStore(tmp_path / "rag.sqlite", client)

    result = store.retrieve("Need a FastAPI backend for CRM sync.", min_examples=1)

    assert result == []
    assert client.embeddings.calls == []


def test_store_update_outcome_and_retrieve_similar_bid(tmp_path) -> None:
    client = FakeOpenAI()
    store = BidRAGStore(tmp_path / "rag.sqlite", client)

    store.store(
        run_id="run-1",
        job_text="Need a FastAPI backend for CRM sync.",
        proposal="I would build the FastAPI service with typed REST endpoints.",
        platform="upwork",
    )
    store.update_outcome("run-1", "responded")

    result = store.retrieve(
        "Need a FastAPI backend for CRM sync.",
        top_k=1,
        min_examples=1,
        similarity_threshold=0.0,
    )

    assert len(result) == 1
    assert result[0]["platform"] == "upwork"
    assert result[0]["outcome"] == "responded"
    assert result[0]["proposal"] == "I would build the FastAPI service with typed REST endpoints."
    assert len(client.embeddings.calls) == 2

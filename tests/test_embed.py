import sqlite3
from contextlib import closing

from threadrecall import Memory


class FakeEmbedder:
    def __init__(self, model_name="fake"):
        self.model_name = model_name
        self.documents = []
        self.queries = []

    def embed(self, texts, *, query=False):
        if query:
            self.queries.extend(texts)
            return [[3.0, 0.0] for _ in texts]
        self.documents.extend(texts)
        return [[2.0, 0.0] if text == "Automobile repair" else [1.0, 10.0] for text in texts]


class RecordingReranker:
    def score(self, query, documents, keyword_scores):
        self.candidates = list(documents)
        return keyword_scores


def test_dense_and_keyword_candidates_reach_reranker():
    reranker = RecordingReranker()
    memory = Memory(reranker=reranker, embedder=FakeEmbedder())
    paraphrase = memory.remember("a", "user", "Automobile repair")
    keyword = memory.remember("b", "user", "Car insurance")

    hits = memory.recall("Car maintenance", candidates=1)
    assert set(reranker.candidates) == {"Automobile repair", "Car insurance"}
    assert {hit.message.id for hit in hits} == {paraphrase, keyword}
    assert all(hit.score == 1 / 61 for hit in hits)
    assert memory.recall("Vehicle servicing", candidates=1)[0].message.id == paraphrase
    memory.close()


def test_tokenless_query_reaches_embedder():
    embedder = FakeEmbedder()
    with closing(Memory(embedder=embedder)) as memory:
        message_id = memory.remember("a", "user", "Automobile repair")
        assert [hit.message.id for hit in memory.recall("🔧")] == [message_id]
        assert embedder.queries == ["🔧"]


def test_document_cache_is_lazy_and_reused_after_reopening(tmp_path):
    path = tmp_path / "memory.db"
    first = FakeEmbedder()
    memory = Memory(path, embedder=first)
    memory.remember("a", "user", "Automobile repair")
    assert first.documents == []
    memory.recall("Car maintenance")
    memory.recall("Vehicle servicing")
    assert first.documents == ["Automobile repair"]
    memory.close()

    second = FakeEmbedder()
    memory = Memory(path, embedder=second)
    memory.recall("Car maintenance")
    assert second.documents == []
    memory.remember("b", "user", "Car insurance")
    memory.recall("Car maintenance")
    assert second.documents == ["Car insurance"]
    memory.close()


def test_delete_clears_vectors_for_every_model(tmp_path):
    path = tmp_path / "memory.db"
    memory = Memory(path, embedder=FakeEmbedder())
    message_id = memory.remember("a", "user", "Automobile repair")
    memory.recall("Car maintenance")

    other = Memory(path, embedder=FakeEmbedder("other"))
    other.recall("Car maintenance")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM message_vectors").fetchone() == (2,)
        assert memory.forget(message_id)
        assert db.execute("SELECT COUNT(*) FROM message_vectors").fetchone() == (0,)
    assert other.recall("Car maintenance") == []
    other.close()
    memory.close()

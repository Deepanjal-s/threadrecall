from contextlib import closing

from leanmem import Memory


class FixedReranker:
    def score(self, query, documents, keyword_scores):
        return [2.0 if "advice" in document else 0.0 for document in documents]


def test_user_prior_and_assistant_exception():
    with closing(Memory(reranker=FixedReranker())) as memory:
        user = memory.remember("one", "user", "pantry herbs")
        assistant = memory.remember("one", "assistant", "pantry advice")
        assert [(hit.message.id, hit.score) for hit in memory.recall("pantry")] == [
            (user, 3.0), (assistant, 2.0)
        ]
        assert [(hit.message.id, hit.score) for hit in memory.recall("What did YOU recommend for the pantry?")] == [
            (assistant, 2.0), (user, 0.0)
        ]
        assert memory.recall("pantry", user_boost=0)[0].message.id == assistant


def test_candidate_and_hit_caps():
    with closing(Memory()) as memory:
        for i in range(40):
            memory.remember(str(i), "user", "pantry")
        assert len(memory.recall("pantry")) == 5
        assert len(memory.recall("pantry", k=40)) == 30
        assert len(memory.recall("pantry", k=5, candidates=2)) == 2
        assert memory.recall("sourdough") == []
        assert memory.recall("pantry", k=0) == []


def test_pairs_stay_in_session_and_render_in_chronological_order():
    with closing(Memory()) as memory:
        memory.store.add_session(
            "recent", [("assistant", "unrelated opener"), ("user", "pantry")], "2025-02-01"
        )
        memory.store.add_session(
            "older", [("user", "pantry with herbs"), ("assistant", "Use a dry shelf.")], "2025-01-01"
        )
        memory.remember("boundary", "assistant", "unrelated reply", "2025-02-02")
        assert len(memory.exchanges("pantry", k=1)) == 1
        assert memory.context("pantry", k=2) == (
            "[2025-01-01 | older]\nuser: pantry with herbs\nassistant: Use a dry shelf.\n"
            "[2025-02-01 | recent]\nuser: pantry"
        )
        assert memory.context("dry shelf", k=1).splitlines()[1:] == [
            "user: pantry with herbs", "assistant: Use a dry shelf."
        ]
        assert memory.context("pantry dry shelf", k=5).count("Use a dry shelf.") == 1


def test_session_header_uses_first_message_date():
    with closing(Memory()) as memory:
        memory.remember("one", "system", "intro", "2025-01-01")
        memory.remember("one", "user", "pantry", "2025-01-02")
        assert memory.context("pantry").startswith("[2025-01-01 | one]")


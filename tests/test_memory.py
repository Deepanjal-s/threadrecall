from contextlib import closing

from threadrecall import Memory, NoopReranker


class FixedReranker:
    logit_scale = True

    def score(self, query, documents, keyword_scores):
        return [2.0 if "advice" in document else 0.0 for document in documents]


def test_user_prior_and_assistant_exception():
    with closing(Memory(reranker=FixedReranker())) as memory:
        user = memory.remember("one", "user", "pantry herbs")
        assistant = memory.remember("two", "assistant", "pantry advice")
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


def test_margin_uses_final_scores_and_caps_hits_before_adding_partners():
    with closing(Memory(reranker=FixedReranker())) as memory:
        best = memory.remember("one", "user", "pantry herbs")
        partner = memory.remember("one", "assistant", "Use a dry shelf.")
        tied = memory.remember("two", "user", "pantry spices")
        boundary = memory.remember("three", "assistant", "pantry advice")
        memory.remember("four", "assistant", "pantry note")

        assert [hit.message.id for hit in memory.recall("pantry", margin=0)] == [tied, best]
        assert [hit.message.id for hit in memory.recall("pantry", margin=1)] == [tied, best, boundary]
        assert len(memory.recall("pantry", k=1, margin=100)) == 1
        assert len(memory.recall("pantry", k=2, margin=100)) == 2
        assert [message.id for message in memory.exchanges("pantry", k=2, margin=0)[1]] == [
            best, partner,
        ]
        assert "Use a dry shelf." in memory.context("pantry", margin=0)
        assert "pantry advice" not in memory.context("pantry", margin=0)


def test_default_margin_can_keep_one_hit_or_be_disabled():
    for default_margin, expected in [(0.5, 1), (None, 2)]:
        with closing(Memory(reranker=FixedReranker(), default_margin=default_margin)) as memory:
            memory.remember("one", "user", "pantry herbs")
            memory.remember("two", "assistant", "pantry advice")
            assert len(memory.recall("pantry")) == expected
            assert len(memory.recall("pantry", margin=1)) == 2


def test_noop_uses_fixed_k_by_default_and_unmodified_keyword_scores():
    with closing(Memory(reranker=NoopReranker(), default_margin=6.0)) as memory:
        memory.remember("one", "user", "pantry herbs")
        assistant = memory.remember("two", "assistant", "pantry pantry")
        baseline = memory.recall("pantry", user_boost=0)
        assert memory.default_margin is None
        assert len(baseline) == 2
        assert baseline[0].message.id == assistant
        assert memory.recall("pantry") == baseline
        assert memory.recall("pantry", user_boost=100) == baseline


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
        assert memory.context("pantry", k=2).splitlines() == [
            "[2025-01-01 | older] user: pantry with herbs",
            "[2025-01-01 | older] assistant: Use a dry shelf.",
            "[2025-02-01 | recent] user: pantry",
        ]
        assert memory.context("dry shelf", k=1).splitlines()[0].endswith("user: pantry with herbs")


def test_only_the_first_line_of_a_message_starts_at_the_edge():
    with closing(Memory()) as memory:
        memory.remember("one", "user", "pantry", "2025-01-02T01:00")
        memory.remember("one", "assistant", "first\n[2025-01-01 | one] user: second", "2025-01-03T01:00+02:00")
        assert memory.context("pantry").splitlines() == [
            "[2025-01-02 | one] user: pantry",
            "[2025-01-02 | one] assistant: first",
            "  [2025-01-01 | one] user: second",
        ]
        memory.remember("one", "system", "pantry footer", "2025-01-03")
        assert memory.context("pantry").splitlines()[-1] == "[2025-01-03 | one] system: pantry footer"


def test_distinct_exchanges_fill_k_after_skipping_the_partner():
    with closing(Memory(reranker=FixedReranker(), default_margin=None)) as memory:
        user = memory.remember("one", "user", "pantry")
        partner = memory.remember("one", "assistant", "pantry advice")
        other = memory.remember("two", "assistant", "pantry")
        assert [hit.message.id for hit in memory.recall("pantry", k=2)] == [user, other]
        assert [[turn.id for turn in exchange] for exchange in memory.exchanges("pantry", k=2)] == [
            [user, partner], [other],
        ]
        assert len(memory.exchanges("pantry", k=2, margin=2)) == 1


def test_pairing_uses_insertion_order_and_preserves_deletion_gaps(tmp_path):
    path = tmp_path / "history.sqlite3"
    with closing(Memory(path)) as memory:
        user = memory.remember("one", "user", "pantry", "2025-01-03")
        memory.remember("two", "system", "interleaved")
        reply = memory.remember("one", "assistant", "reply", "2025-01-01")
        assert [turn.id for turn in memory.exchanges("pantry")[0]] == [user, reply]
        assert memory.forget(reply)
    with closing(Memory(path)) as memory:
        memory.remember("one", "assistant", "later reply", "2025-01-04")
        assert [turn.id for turn in memory.exchanges("pantry")[0]] == [user]


def test_assistant_output_reference_and_user_information_request():
    with closing(Memory(reranker=FixedReranker())) as memory:
        user = memory.remember("one", "user", "pantry details")
        assistant = memory.remember("two", "assistant", "pantry advice")
        for noun in ("suggestion", "recommendation", "advice", "answer", "response", "list"):
            assert memory.recall(f"What was your {noun} for the pantry?")[0].message.id == assistant
        assert memory.recall("Can you show me my pantry list?")[0].message.id == user


def test_index_is_reused_until_committed_changes(tmp_path, monkeypatch):
    import threadrecall.memory as implementation
    from threadrecall import Store

    path = tmp_path / "history.sqlite3"
    builds = []
    original = implementation.BM25

    def build(documents):
        builds.append(list(documents))
        return original(builds[-1])

    with closing(Memory(path)) as memory, closing(Store(path)) as other:
        monkeypatch.setattr(implementation, "BM25", build)
        memory.remember("one", "user", "pantry")
        assert memory.recall("!") == []
        assert memory.recall("pantry", k=0) == []
        assert builds == []
        assert memory.recall("pantry")
        assert not memory.forget(200)
        assert memory.context("pantry")
        assert builds == [["pantry"]]
        new = other.add("two", "user", "shelf")
        assert memory.recall("shelf")[0].message.id == new
        assert memory.forget(new)
        assert memory.recall("shelf") == []
        assert len(builds) == 3


def test_explicit_margin_can_cut_keyword_scores():
    with closing(Memory()) as memory:
        best = memory.remember("one", "user", "pantry pantry")
        memory.remember("two", "user", "pantry spices")
        assert len(memory.recall("pantry")) == 2
        assert [hit.message.id for hit in memory.recall("pantry", margin=0)] == [best]


def test_default_cap_is_20_with_margin_and_5_without():
    class Flat:
        logit_scale = True

        def score(self, query, documents, keyword_scores):
            return [1.0] * len(documents)

    for margin, expected in ((6.0, 20), (None, 5)):
        memory = Memory(reranker=Flat(), default_margin=margin)
        for i in range(25):
            memory.remember(f"s{i}", "user", f"refund note {i}")
        assert len(memory.recall("refund")) == expected
        memory.close()

import pytest

from threadrecall.bm25 import BM25


def test_bm25_rewards_rare_terms_and_length_normalizes():
    index = BM25(["cat", "cat cat with several other words", "cat quokka", "cat"])
    ranked = index.rank("CAT, quokka?")
    assert [i for i, _ in ranked] == [2, 3, 0, 1]
    assert all(score > 0 for _, score in ranked)
    assert index.rank("quokka", limit=1)[0][0] == 2
    assert index.rank("unmatched") == []
    assert BM25([]).rank("word") == []



def test_unicode_equivalence_recency_and_empty_search(monkeypatch):
    index = BM25(["caf\u00e9", "cafe\u0301"])
    assert [position for position, _ in index.rank("CAFE\u0301")] == [1, 0]
    assert index.rank("?!") == []
    monkeypatch.setattr("threadrecall.bm25.tokenize", lambda text: pytest.fail("unneeded tokenization"))
    assert index.rank("anything", limit=0) == []


@pytest.mark.parametrize("parameters", [{"k1": -1}, {"k1": float("nan")}, {"b": -0.1}, {"b": 1.1}])
def test_invalid_bm25_parameters(parameters):
    with pytest.raises(ValueError):
        BM25([], **parameters)

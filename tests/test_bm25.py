from leanmem.bm25 import BM25


def test_bm25_rewards_rare_terms_and_length_normalizes():
    index = BM25(["cat", "cat cat with several other words", "cat quokka", "cat"])
    ranked = index.rank("CAT, quokka?")
    assert [i for i, _ in ranked] == [2, 0, 3, 1]
    assert all(score > 0 for _, score in ranked)
    assert index.rank("quokka", limit=1)[0][0] == 2
    assert index.rank("unmatched") == []
    assert BM25([]).rank("word") == []


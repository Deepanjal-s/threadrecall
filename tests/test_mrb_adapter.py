from contextlib import closing
from dataclasses import dataclass

from integrations.mrb_adapter import ThreadrecallAdapter
from threadrecall import NoopReranker


@dataclass
class BenchMessage:
    id: str
    role: str
    content: str
    tokens: int


def test_benchmark_adapter_returns_original_ids_within_budget():
    with closing(ThreadrecallAdapter(reranker=NoopReranker())) as adapter:
        user = BenchMessage("a:0", "user", "quokka", 3)
        reply = BenchMessage("a:1", "assistant", "OK", 2)
        unmatched = BenchMessage("b:0", "assistant", "other", 2)
        adapter.reset(5)
        for message in (user, reply, unmatched, user, reply):
            adapter.add(message)
        assert adapter.context("quokka") == ["a:0", "a:1"]

        adapter.reset(3)
        adapter.add(user)
        adapter.add(reply)
        assert adapter.context("quokka") == []


def test_oversized_exchange_does_not_use_a_slot():
    with closing(ThreadrecallAdapter(k=1, reranker=NoopReranker())) as adapter:
        adapter.reset(2)
        adapter.add(BenchMessage("a:0", "user", "quokka habitat", 2))
        adapter.add(BenchMessage("b:0", "user", "quokka quokka quokka", 2))
        adapter.add(BenchMessage("b:1", "assistant", "OK", 1))
        assert adapter.context("quokka") == ["a:0"]


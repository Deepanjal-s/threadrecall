from contextlib import closing
from dataclasses import dataclass

from integrations.mrb_adapter import LeanmemAdapter
from leanmem import NoopReranker


@dataclass
class BenchMessage:
    id: str
    role: str
    content: str
    tokens: int


def test_benchmark_adapter_returns_original_ids_within_budget():
    with closing(LeanmemAdapter(reranker=NoopReranker())) as adapter:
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


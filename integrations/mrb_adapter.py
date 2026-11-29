"""Evaluate threadrecall through memory-recall-bench's MemoryAdapter protocol."""
from __future__ import annotations

from typing import TYPE_CHECKING

from threadrecall import CrossEncoderReranker, Memory, Reranker

if TYPE_CHECKING:
    from memory_recall_bench.types import Message


class ThreadrecallAdapter:
    name = "threadrecall"

    def __init__(
        self, *, k: int = 5, candidates: int = 30, user_boost: float = 3.0,
        reranker: Reranker | None = None,
    ) -> None:
        self.k = k
        self.candidates = candidates
        self.user_boost = user_boost
        self.reranker = reranker if reranker is not None else CrossEncoderReranker()
        self._memory: Memory | None = None

    def reset(self, budget_tokens: int) -> None:
        self.close()
        self._memory = Memory(reranker=self.reranker, default_margin=None)
        self._budget = budget_tokens
        self._original: dict[int, Message] = {}
        self._seen: set[str] = set()

    def add(self, message: Message) -> None:
        # LongMemEval haystacks can repeat a session with the same message IDs.
        if message.id in self._seen:
            return
        session_id, _, _ = message.id.rpartition(":")
        message_id = self._memory.remember(
            session_id, message.role, message.content, created_at="1970-01-01"
        )
        self._original[message_id] = message
        self._seen.add(message.id)

    def context(self, query: str) -> list[str]:
        if self.k <= 0:
            return []
        kept: set[int] = set()
        remaining = self._budget
        slots = self.k
        for exchange in self._memory.exchanges(query, self.candidates, self.candidates, self.user_boost):
            new = {message.id for message in exchange} - kept
            cost = sum(self._original[message_id].tokens for message_id in new)
            if cost <= remaining:
                kept.update(new)
                remaining -= cost
                slots -= 1
                if slots == 0:
                    break
        return [self._original[message_id].id for message_id in sorted(kept)]

    def close(self) -> None:
        if self._memory is not None:
            self._memory.close()
            self._memory = None


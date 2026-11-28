"""Retrieve a capped set of high-ranked hits and their reply partners."""
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .bm25 import BM25
from .rerank import NoopReranker, Reranker
from .store import Message, Store

_AA = re.compile(
    r"\byou\b.*\b(said|say|told|tell|mention|recommend|suggest|gave|give|list|provide|explain)",
    re.I,
)


@dataclass(frozen=True)
class Hit:
    message: Message
    score: float


class Memory:
    def __init__(self, path: str | Path = ":memory:", reranker: Reranker | None = None) -> None:
        self.store = Store(path)
        self.reranker = reranker if reranker is not None else NoopReranker()

    def remember(self, session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        return self.store.add(session_id, role, content, created_at)

    def forget(self, message_id: int) -> bool:
        return self.store.delete(message_id)

    def close(self) -> None:
        self.store.close()

    def _rank(
        self, messages: list[Message], query: str, k: int, candidates: int, user_boost: float
    ) -> list[Hit]:
        if k <= 0 or candidates <= 0:
            return []
        keyword_hits = BM25(message.content for message in messages).rank(query, candidates)
        if not keyword_hits:
            return []
        selected = [messages[index] for index, _ in keyword_hits]
        scores = self.reranker.score(
            query, [message.content for message in selected], [score for _, score in keyword_hits]
        )
        if len(scores) != len(selected):
            raise ValueError("Reranker must return one score per candidate")
        boost = 0.0 if _AA.search(query) else user_boost
        hits = [
            Hit(message, float(score) + (boost if message.role == "user" else 0.0))
            for message, score in zip(selected, scores)
        ]
        return sorted(hits, key=lambda hit: -hit.score)[:k]

    def recall(self, query: str, k: int = 5, candidates: int = 30, user_boost: float = 3.0) -> list[Hit]:
        """Return ranked hits with final scores."""
        return self._rank(self.store.export(), query, k, candidates, user_boost)

    def exchanges(
        self, query: str, k: int = 5, candidates: int = 30, user_boost: float = 3.0
    ) -> list[tuple[Message, ...]]:
        """Return each ranked hit first, followed by its partner when present."""
        return self._exchanges(self.store.export(), query, k, candidates, user_boost)

    def _exchanges(
        self, messages: list[Message], query: str, k: int, candidates: int, user_boost: float
    ) -> list[tuple[Message, ...]]:
        sessions: dict[str, list[Message]] = defaultdict(list)
        positions = {}
        for message in messages:
            session = sessions[message.session_id]
            positions[message.id] = len(session)
            session.append(message)
        exchanges = []
        for hit in self._rank(messages, query, k, candidates, user_boost):
            message = hit.message
            session = sessions[message.session_id]
            index = positions[message.id]
            if message.role == "user" and index + 1 < len(session) and session[index + 1].role == "assistant":
                exchanges.append((message, session[index + 1]))
            elif message.role == "assistant" and index > 0 and session[index - 1].role == "user":
                exchanges.append((message, session[index - 1]))
            else:
                exchanges.append((message,))
        return exchanges

    def context(self, query: str, k: int = 5, candidates: int = 30, user_boost: float = 3.0) -> str:
        messages = self.store.export()
        exchanges = self._exchanges(messages, query, k, candidates, user_boost)
        selected = {message.id: message for exchange in exchanges for message in exchange}
        dates = {}
        for message in messages:
            dates.setdefault(message.session_id, message.created_at[:10])
        lines = []
        previous = None
        for message in sorted(selected.values(), key=lambda item: (item.created_at, item.id)):
            if message.session_id != previous:
                date = dates[message.session_id]
                lines.append(f"[{date} | {message.session_id}]")
                previous = message.session_id
            lines.append(f"{message.role}: {message.content}")
        return "\n".join(lines)


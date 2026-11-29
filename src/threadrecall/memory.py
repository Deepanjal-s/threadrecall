"""Retrieve a capped set of high-ranked exchanges."""
import math
import re
from dataclasses import dataclass
from heapq import nlargest
from pathlib import Path
from threading import Lock

from .bm25 import BM25, tokenize
from .embed import Embedder, _normalize
from .rerank import NoopReranker, Reranker
from .store import Message, Store

_REQUEST = re.compile(r"\b(?:can|could|would|will)\s+you\b", re.I)
_ASSISTANT_OUTPUT = re.compile(
    r"\byour\s+(?:suggestion|recommendation|advice|answer|response|list)s?\b"
    r"|\byou\s+(?:(?:previously|earlier)\s+)?"
    r"(?:said|say|told|tell|mention(?:ed)?|recommend(?:ed)?|suggest(?:ed)?|gave|give|"
    r"list(?:ed)?|provid(?:e|ed)|explain(?:ed)?)\b",
    re.I,
)


@dataclass(frozen=True)
class Hit:
    message: Message
    score: float


def _validate_margin(margin: float | None) -> None:
    if margin is not None and (not math.isfinite(margin) or margin < 0):
        raise ValueError("margin must be finite and >= 0")


class Memory:
    def __init__(
        self, path: str | Path = ":memory:", reranker: Reranker | None = None, *,
        default_margin: float | None = 6.0, embedder: Embedder | None = None,
    ) -> None:
        _validate_margin(default_margin)
        self.store = Store(path)
        self.embedder = embedder
        self.reranker = reranker if reranker is not None else NoopReranker()
        self.default_margin = default_margin if getattr(self.reranker, "logit_scale", False) else None
        self._recall_lock = Lock()
        self._version = None
        self._messages: list[Message] = []
        self._by_turn: dict[tuple[str, int], Message] = {}
        self._index: BM25 | None = None

    def remember(self, session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        return self.store.add(session_id, role, content, created_at)

    def forget(self, message_id: int) -> bool:
        return self.store.delete(message_id)

    def close(self) -> None:
        with self._recall_lock:
            self.store.close()

    def _dense_rank(self, query: str, candidates: int, embedder: Embedder) -> list[int]:
        model_name = embedder.model_name
        vectors = self.store._vectors(model_name)
        missing = [message for message in self._messages if message.id not in vectors]
        if missing:
            embeddings = embedder.embed([message.content for message in missing])
            if len(embeddings) != len(missing):
                raise ValueError("Embedder must return one vector per message")
            new_vectors = {
                message.id: _normalize(vector) for message, vector in zip(missing, embeddings)
            }
            self.store._cache_vectors(model_name, new_vectors.items())
            vectors.update(new_vectors)

        (embedding,) = embedder.embed([query], query=True)
        query_vector = _normalize(embedding)

        def similarity(index: int) -> float:
            vector = vectors[self._messages[index].id]
            return sum(a * b for a, b in zip(query_vector, vector, strict=True))

        return nlargest(candidates, range(len(self._messages)), key=similarity)

    def _rank(self, query: str, candidates: int, user_boost: float) -> list[Hit]:
        version, messages = self.store._snapshot(self._version)
        if messages is not None:
            self._index = BM25(message.content for message in messages)
            self._messages = messages
            self._by_turn = {(message.session_id, message.turn_index): message for message in messages}
            self._version = version
        assert self._index is not None
        keyword_hits = self._index.rank(query, candidates)
        ranked = keyword_hits
        if self.embedder is not None and self._messages:
            dense_hits = self._dense_rank(query, candidates, self.embedder)
            fused: dict[int, float] = {}
            for indices in ([index for index, _ in keyword_hits], dense_hits):
                for rank, index in enumerate(indices, 1):
                    fused[index] = fused.get(index, 0.0) + 1.0 / (60 + rank)
            ranked = sorted(fused.items(), key=lambda hit: hit[1], reverse=True)
        if not ranked:
            return []
        selected = [self._messages[index] for index, _ in ranked]
        scores = self.reranker.score(
            query, [message.content for message in selected], [score for _, score in ranked]
        )
        if len(scores) != len(selected):
            raise ValueError("Reranker must return one score per candidate")
        asks_assistant = _ASSISTANT_OUTPUT.search(_REQUEST.sub(" ", query))
        boost = user_boost if getattr(self.reranker, "logit_scale", False) and not asks_assistant else 0.0
        hits = [
            Hit(message, float(score) + (boost if message.role == "user" else 0.0))
            for message, score in zip(selected, scores)
        ]
        return sorted(
            hits, key=lambda hit: (hit.score, hit.message.created_at, hit.message.id), reverse=True
        )

    def _select(
        self, query: str, k: int | None, candidates: int, user_boost: float, margin: float | None,
    ) -> list[tuple[Hit, tuple[Message, ...]]]:
        _validate_margin(margin)
        margin = self.default_margin if margin is None else margin
        if k is None:  # the score cut was measured with a 20-hit cap; a fixed cut with 5
            k = 20 if margin is not None else 5
        if k <= 0 or candidates <= 0 or (self.embedder is None and not tokenize(query)):
            return []
        with self._recall_lock:
            hits = self._rank(query, candidates, user_boost)
            selected = []
            covered = set()
            for hit in hits:
                if selected and margin is not None and hit.score < hits[0].score - margin:
                    break
                message = hit.message
                if message.id in covered:
                    continue
                exchange = (message,)
                if message.role in ("user", "assistant"):
                    offset, role = (1, "assistant") if message.role == "user" else (-1, "user")
                    partner = self._by_turn.get((message.session_id, message.turn_index + offset))
                    if partner is not None and partner.role == role:
                        exchange = (message, partner)
                selected.append((hit, exchange))
                covered.update(turn.id for turn in exchange)
                if len(selected) == k:
                    break
            return selected

    def recall(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None,
    ) -> list[Hit]:
        """Return up to k ranked hits, one per exchange."""
        return [hit for hit, _ in self._select(query, k, candidates, user_boost, margin)]

    def exchanges(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None,
    ) -> list[tuple[Message, ...]]:
        """Return each ranked hit first, followed by its partner when present."""
        return [exchange for _, exchange in self._select(query, k, candidates, user_boost, margin)]

    def context(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None,
    ) -> str:
        exchanges = self.exchanges(query, k, candidates, user_boost, margin)
        messages = sorted((message for exchange in exchanges for message in exchange),
                          key=lambda message: (message.created_at, message.id))
        return "\n".join(
            f"[{message.created_at[:10]} | {message.session_id}] {message.role}: {line}"
            for message in messages
            for line in message.content.splitlines() or [""]
        )

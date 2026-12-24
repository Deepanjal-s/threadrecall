"""Retrieve a capped set of high-ranked exchanges."""
import hashlib
import math
import re
from dataclasses import dataclass
from heapq import nlargest
from pathlib import Path
from threading import Lock

from .bm25 import BM25, tokenize
from .embed import Embedder, _normalize
from .exports import read_export
from .rerank import NoopReranker, Reranker
from .sift import FULL, SHORT, SKIP, Decision, sift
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


@dataclass(frozen=True)
class ImportResult:
    """What an import found. The numbers cover the whole export, new_chats only what was not stored before."""
    chats: int
    new_chats: int
    messages: int
    shortened: int
    skipped: int
    letters: int
    stored_letters: int


def _render(message: Message) -> str:
    """Only the first line starts at the edge, so no text inside a message can pass for another message."""
    text = "\n  ".join(message.content.splitlines())
    return f"[{message.created_at[:10]} | {message.session_id}] {message.role}: {text}"


def _tokens(message: Message) -> int:
    return -(-(len(_render(message)) + 1) // 4)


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

    def import_chats(self, path: str | Path, everything: bool = False) -> ImportResult:
        """Store the chats of a ChatGPT or Claude export: the ZIP file or the conversations.json inside it.

        What the person says is stored in full and long replies only as an outline, unless everything is true.
        Import a newer export at any time. Chats that did not change are left alone, and what was forgotten stays so.
        """
        chats = read_export(path)
        if everything:
            decisions = [[Decision(FULL, "everything", turn.text) for turn in chat.turns] for chat in chats]
        else:
            decisions = sift([[(turn.role, turn.text) for turn in chat.turns] for chat in chats])
        new = letters = stored = 0
        for chat, chat_decisions in zip(chats, decisions, strict=True):
            rows, digest = [], hashlib.sha256(repr((2, everything, chat.title)).encode("utf-8", "replace"))
            title = "" if chat.title == "No title" else chat.title
            for number, (turn, decision) in enumerate(zip(chat.turns, chat_decisions, strict=True)):
                digest.update(repr((turn.role, turn.text)).encode("utf-8", "replace"))
                letters += len(turn.text)
                stored += min(len(turn.text), len(decision.kept) + len(" ".join(decision.keywords)))
                if decision.how == SKIP:
                    rows.append(None)
                    continue
                # The title helps to find a question and its reply. It counts once for both.
                answers = turn.role == "assistant" and number and rows[-1] and rows[-1][0] == "user"
                keywords = [*decision.keywords, *(() if answers or not title else (title,))]
                original = hashlib.blake2b(f"{turn.role}:{turn.text}".encode("utf-8", "replace"), digest_size=16).digest()
                rows.append((turn.role, decision.kept, turn.created_at or chat.created_at, " ".join(keywords), original))
            new += self.store.import_chat(chat.id, chat.title, digest.hexdigest(), rows)
        every = [decision.how for chat in decisions for decision in chat]
        return ImportResult(len(chats), new, len(every), every.count(SHORT), every.count(SKIP), letters, stored)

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
            self._index = BM25(
                f"{message.content} {message.keywords}" if message.keywords else message.content for message in messages
            )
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
        max_tokens: int | None,
    ) -> list[tuple[Hit, tuple[Message, ...]]]:
        _validate_margin(margin)
        margin = self.default_margin if margin is None else margin
        if k is None:  # the score cut was measured with a 20-hit cap; a fixed cut with 5
            k = 20 if margin is not None else 5 if max_tokens is None else max(candidates, max_tokens)
        if max_tokens is not None:  # enough short messages to fill the space
            candidates = max(candidates, max_tokens // 50)
        if k <= 0 or candidates <= 0 or (self.embedder is None and not tokenize(query)):
            return []
        with self._recall_lock:
            hits = self._rank(query, candidates, user_boost)
            selected = []
            covered = set()
            used = 0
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
                if max_tokens is not None:
                    used += sum(_tokens(turn) for turn in exchange if turn.id not in covered)
                    if used > max_tokens and selected:
                        break
                selected.append((hit, exchange))
                covered.update(turn.id for turn in exchange)
                if len(selected) == k:
                    break
            return selected

    def recall(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None, max_tokens: int | None = None,
    ) -> list[Hit]:
        """Return up to k ranked hits, one per exchange.

        With max_tokens, take the best exchanges until their text in context() fills that space (about four letters
        per token). The first one is always returned.
        """
        return [hit for hit, _ in self._select(query, k, candidates, user_boost, margin, max_tokens)]

    def exchanges(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None, max_tokens: int | None = None,
    ) -> list[tuple[Message, ...]]:
        """Return each ranked hit first, followed by its partner when present."""
        return [exchange for _, exchange in self._select(query, k, candidates, user_boost, margin, max_tokens)]

    def context(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None, max_tokens: int | None = None,
    ) -> str:
        exchanges = self.exchanges(query, k, candidates, user_boost, margin, max_tokens)
        messages = sorted((message for exchange in exchanges for message in exchange),
                          key=lambda message: (message.created_at, message.id))
        return "\n".join(map(_render, messages))

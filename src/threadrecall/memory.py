"""Retrieve a capped set of high-ranked exchanges."""
import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, replace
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


_LEAST_TOKENS = 30  # less space than this holds little more than the date and the title


def _render(message: Message) -> str:
    """Only the first line starts at the edge, so no text inside a message can pass for another message."""
    text = "\n  ".join(message.content.splitlines())
    return f"[{message.created_at[:10]} | {message.session_id}] {message.role}: {text}"


def _asks_assistant(query: str) -> bool:
    return bool(_ASSISTANT_OUTPUT.search(_REQUEST.sub(" ", query)))


def _fill(
    ranked: list[tuple[Hit, tuple[Message, ...]]], max_tokens: int, replies_first: bool,
) -> list[tuple[Hit, tuple[Message, ...]]]:
    """Take the best exchange, then the user's messages, then the replies, each from best to worst, while they fit.

    The user's messages are short and hold most of the facts. One long reply would push many of them out, so the
    reply of the best exchange goes first only if it needs at most a third of the space. The message that matches
    best is always there. If it is a long reply, it gets at most half of the space.
    """
    if not ranked:
        return []
    top = ranked[0][0].message
    messages = [message for _, exchange in ranked for message in exchange]
    best = [message for message in ranked[0][1] if replies_first or message is top or message.role == "user"
            or _tokens(message) <= max_tokens / 3]
    first = best + ([message for _, exchange in ranked[1:3] for message in exchange if message.role != "user"]
                    if replies_first else [])
    chosen: dict[int, Message] = {}
    left = max_tokens
    for message in [*first, *sorted(messages, key=lambda message: message.role != "user")]:
        if message.id in chosen:
            continue
        room = left if replies_first or message.role == "user" or message is not top else min(left, max_tokens // 2)
        if message in best and _tokens(message) > room >= _LEAST_TOKENS:
            message = _cut(message, room)
        if _tokens(message) <= left:
            chosen[message.id] = message
            left -= _tokens(message)
    if not chosen:
        return [(ranked[0][0], (_cut(top, _LEAST_TOKENS),))]
    filled = [(hit, tuple(chosen[message.id] for message in exchange if message.id in chosen)) for hit, exchange in ranked]
    return [(hit, exchange) for hit, exchange in filled if exchange]


def _tokens(message: Message) -> int:
    return -(-(len(_render(message)) + 1) // 4)


def _cut(message: Message, tokens: int) -> Message:
    """The beginning of a message that is too long, at least 20 letters of it."""
    letters = len(message.content)
    while _tokens(message) > tokens and letters > 20:
        letters = max(20, min(letters - 1, letters - 4 * (_tokens(message) - tokens)))
        message = replace(message, content=message.content[:letters].rstrip("…") + "…")
    return message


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

        What the person writes is stored in full and long replies only as an outline, unless everything is true.
        Import a newer export at any time. Chats that did not change are left alone, what was forgotten stays so, and
        a chat that was stored with everything stays complete.
        """
        chats, complete = read_export(path), self.store.complete_chats()
        decisions = sift([[(turn.role, turn.text) for turn in chat.turns] for chat in chats])
        for number, chat in enumerate(chats):
            if everything or chat.id in complete:
                decisions[number] = [Decision(FULL, "everything", turn.text) for turn in chat.turns]
        new = letters = stored = 0
        for chat, chat_decisions in zip(chats, decisions, strict=True):
            rows, digest, seen = [], hashlib.sha256(repr((3, chat.title)).encode()), Counter()
            title = "" if chat.title == "No title" else chat.title
            for number, (turn, decision) in enumerate(zip(chat.turns, chat_decisions, strict=True)):
                digest.update(repr((turn.role, turn.text)).encode())
                letters += len(turn.text)
                stored += len(decision.kept) + len(" ".join(decision.keywords))
                # The number tells two equal messages of one chat apart.
                original = f"{turn.role}:{seen[turn.role, turn.text]}:{turn.text}"
                seen[turn.role, turn.text] += 1
                if decision.how == SKIP:
                    rows.append(None)
                    continue
                # The title helps to find a question and its reply. It counts once for both.
                answers = turn.role == "assistant" and number and rows[-1] and rows[-1][0] == "user"
                keywords = [*decision.keywords, *(() if answers or not title else (title,))]
                rows.append((turn.role, decision.kept, turn.created_at or chat.created_at, " ".join(keywords),
                             hashlib.blake2b(original.encode(), digest_size=16).digest()))
            new += self.store.import_chat(
                chat.id, chat.title, digest.hexdigest(), chat.updated_at, everything or chat.id in complete, rows)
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
        boost = user_boost if getattr(self.reranker, "logit_scale", False) and not _asks_assistant(query) else 0.0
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
            return selected if max_tokens is None else _fill(selected, max_tokens, _asks_assistant(query))

    def recall(
        self, query: str, k: int | None = None, candidates: int = 30, user_boost: float = 3.0,
        margin: float | None = None, max_tokens: int | None = None,
    ) -> list[Hit]:
        """Return up to k ranked hits, one per exchange.

        With max_tokens, fill that space (about four letters per token, counted on the text of context()): the best
        exchange first, then the user's messages, then the replies. An exchange can then lack one side, and the best
        message is cut if it is longer than the space.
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

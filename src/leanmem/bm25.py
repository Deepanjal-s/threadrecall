"""Okapi BM25 over a collection of message strings."""
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


class BM25:
    def __init__(self, documents: Iterable[str], k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = []
        for index, document in enumerate(documents):
            counts = Counter(_WORD.findall(document.casefold()))
            lengths.append(sum(counts.values()))
            for term, frequency in counts.items():
                self._postings[term].append((index, frequency))
        self._size = len(lengths)
        mean_length = sum(lengths) / max(1, self._size) or 1.0
        self._norms = [k1 * (1 - b + b * length / mean_length) for length in lengths]

    def rank(self, query: str, limit: int = 30) -> list[tuple[int, float]]:
        """Return positive-scoring (document index, score) pairs, best first."""
        scores: dict[int, float] = defaultdict(float)
        for term in dict.fromkeys(_WORD.findall(query.casefold())):
            postings = self._postings.get(term, ())
            df = len(postings)
            idf = math.log1p((self._size - df + 0.5) / (df + 0.5))
            for index, frequency in postings:
                scores[index] += idf * frequency * (self._k1 + 1) / (frequency + self._norms[index])
        return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:max(0, limit)]


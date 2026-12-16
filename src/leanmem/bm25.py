"""Okapi BM25 over a collection of message strings."""
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _WORD.findall(unicodedata.normalize("NFC", text.casefold()))


class BM25:
    def __init__(self, documents: Iterable[str], k1: float = 1.5, b: float = 0.75) -> None:
        if not math.isfinite(k1) or k1 < 0:
            raise ValueError("k1 must be finite and >= 0")
        if not 0 <= b <= 1:
            raise ValueError("b must be between 0 and 1")
        self._k1 = k1
        self._postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = []
        for index, document in enumerate(documents):
            counts = Counter(tokenize(document))
            lengths.append(sum(counts.values()))
            for term, frequency in counts.items():
                self._postings[term].append((index, frequency))
        self._size = len(lengths)
        mean_length = sum(lengths) / max(1, self._size) or 1.0
        self._norms = [k1 * (1 - b + b * length / mean_length) for length in lengths]

    def rank(self, query: str, limit: int = 30) -> list[tuple[int, float]]:
        """Rank matches, breaking ties toward later documents in input order."""
        if limit <= 0:
            return []
        scores: dict[int, float] = defaultdict(float)
        for term in dict.fromkeys(tokenize(query)):
            postings = self._postings.get(term, ())
            if not postings:
                continue
            df = len(postings)
            idf = math.log1p((self._size - df + 0.5) / (df + 0.5))
            for index, frequency in postings:
                scores[index] += idf * frequency * (self._k1 + 1) / (frequency + self._norms[index])
        return sorted(scores.items(), key=lambda item: (-item[1], -item[0]))[:limit]

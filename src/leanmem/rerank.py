"""Optional relevance scoring for BM25 candidates."""
from collections.abc import Sequence
from typing import Protocol


class Reranker(Protocol):
    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> Sequence[float]:
        """Return one relevance score per document in input order."""
        ...


class NoopReranker:
    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> Sequence[float]:
        return keyword_scores


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_name = model_name
        self._model = None

    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> Sequence[float]:
        if not documents:
            return []
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as exc:
                raise RuntimeError("Install leanmem[rerank] to use the cross-encoder") from exc
            self._model = CrossEncoder(self.model_name)
        # The role prior is calibrated on raw logits.
        from torch.nn import Identity

        predictions = self._model.predict(
            [(query, document[:2000]) for document in documents],
            activation_fn=Identity(), show_progress_bar=False,
        )
        return [float(score) for score in predictions]


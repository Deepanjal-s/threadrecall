"""Optional relevance scoring for BM25 candidates."""
from collections.abc import Sequence
from typing import Protocol


class Reranker(Protocol):
    logit_scale: bool

    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> Sequence[float]:
        """Return one relevance score per document in input order."""
        ...


class NoopReranker:
    logit_scale: bool = False

    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> Sequence[float]:
        return keyword_scores


class CrossEncoderReranker:
    logit_scale: bool = True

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
                raise RuntimeError("Install threadrecall[rerank] to use the cross-encoder") from exc
            self._model = CrossEncoder(self.model_name)
        # The role prior is calibrated on raw logits.
        from torch.nn import Identity

        predictions = self._model.predict(
            [(query, document[:2000]) for document in documents],
            activation_fn=Identity(), show_progress_bar=False,
        )
        return [float(score) for score in predictions]


def make_reranker(backend: str = "auto") -> Reranker:
    from importlib.util import find_spec

    if backend == "onnx" or (backend == "auto" and all(
        find_spec(package) for package in ("onnxruntime", "tokenizers", "huggingface_hub")
    )):
        from .rerank_onnx import OnnxCrossEncoderReranker

        return OnnxCrossEncoderReranker()
    if backend == "sentence-transformers" or (backend == "auto" and find_spec("sentence_transformers")):
        return CrossEncoderReranker()
    if backend in ("auto", "noop"):
        return NoopReranker()
    raise ValueError(f"Unknown reranker backend: {backend!r}")

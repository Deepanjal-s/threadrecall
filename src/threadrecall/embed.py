"""Optional local embeddings for dense candidate retrieval."""
import math
from collections.abc import Sequence
from threading import Lock
from typing import Protocol

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    @property
    def model_name(self) -> str:
        """Stable cache key for compatible document and query embeddings."""
        ...

    def embed(self, texts: Sequence[str], *, query: bool = False) -> Sequence[Sequence[float]]:
        """Return one vector per text, in input order."""
        ...


def _normalize(vector: Sequence[float]) -> list[float]:
    norm = math.hypot(*vector)
    return [value / norm for value in vector] if norm else list(vector)


class OnnxEmbedder:
    """Encode English text using the official BGE small ONNX export on CPU."""

    def __init__(
        self, *, local_files_only: bool = False, batch_size: int = 32,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.local_files_only = local_files_only
        self.batch_size = batch_size
        self._backend = None
        self._lock = Lock()

    @property
    def model_name(self) -> str:
        return DEFAULT_MODEL

    def _load(self):
        try:
            from huggingface_hub import hf_hub_download
            from onnxruntime import InferenceSession
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise RuntimeError("Install threadrecall[onnx] to use OnnxEmbedder") from exc

        model_path = hf_hub_download(
            DEFAULT_MODEL, "onnx/model.onnx", local_files_only=self.local_files_only,
        )
        tokenizer_path = hf_hub_download(
            DEFAULT_MODEL, "tokenizer.json", local_files_only=self.local_files_only,
        )
        tokenizer = Tokenizer.from_file(tokenizer_path)
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
        session = InferenceSession(model_path, providers=["CPUExecutionProvider"])
        return tokenizer, session

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        if len(texts) == 0:
            return []
        with self._lock:
            if self._backend is None:
                self._backend = self._load()
        from numpy import asarray

        tokenizer, session = self._backend
        input_fields = {
            "input_ids": "ids",
            "attention_mask": "attention_mask",
            "token_type_ids": "type_ids",
        }
        inputs = {entry.name: input_fields[entry.name] for entry in session.get_inputs()}
        vectors = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start:start + self.batch_size]
            encodings = tokenizer.encode_batch([_QUERY_PREFIX + text for text in batch] if query else list(batch))
            feed = {
                name: asarray([getattr(encoding, field) for encoding in encodings], dtype="int64")
                for name, field in inputs.items()
            }
            (hidden_states,) = session.run(["last_hidden_state"], feed)
            vectors.extend(_normalize(vector.tolist()) for vector in hidden_states[:, 0, :])
        return vectors

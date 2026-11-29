"""CPU scoring with the MiniLM ONNX export."""
from collections.abc import Sequence
from pathlib import Path

DEFAULT_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"


class OnnxCrossEncoderReranker:
    logit_scale: bool = True

    def __init__(
        self, model_path: str | Path | None = None, *, batch_size: int = 32,
        local_files_only: bool = False,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.model_path = Path(model_path) if model_path is not None else None
        self.batch_size = batch_size
        self.local_files_only = local_files_only
        self._backend = None

    def _load(self):
        try:
            from onnxruntime import InferenceSession
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise RuntimeError("Install threadrecall[onnx] to use the ONNX cross-encoder") from exc

        model = self.model_path
        if model is None:
            from huggingface_hub import hf_hub_download

            model = Path(hf_hub_download(
                DEFAULT_MODEL, "onnx/model.onnx", local_files_only=self.local_files_only,
            ))
            tokenizer_path = Path(hf_hub_download(
                DEFAULT_MODEL, "tokenizer.json", local_files_only=self.local_files_only,
            ))
        else:
            if model.is_dir():
                tokenizer_path = model / "tokenizer.json"
                flat_export = model / "model.onnx"
                model = flat_export if flat_export.is_file() else model / "onnx" / "model.onnx"
            else:
                tokenizer_path = model.with_name("tokenizer.json")
                if not tokenizer_path.is_file() and model.parent.name == "onnx":
                    tokenizer_path = model.parent.parent / "tokenizer.json"
            for path in (model, tokenizer_path):
                if not path.is_file():
                    raise FileNotFoundError(path)

        tokenizer = Tokenizer.from_file(str(tokenizer_path))
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
        session = InferenceSession(str(model), providers=["CPUExecutionProvider"])
        return tokenizer, session

    def score(
        self, query: str, documents: Sequence[str], keyword_scores: Sequence[float]
    ) -> list[float]:
        if not documents:
            return []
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
        scores = []
        for start in range(0, len(documents), self.batch_size):
            batch = documents[start:start + self.batch_size]
            encodings = tokenizer.encode_batch([(query, document) for document in batch])
            feed = {
                name: asarray([getattr(encoding, field) for encoding in encodings], dtype="int64")
                for name, field in inputs.items()
            }
            (logits,) = session.run(["logits"], feed)
            if logits.shape not in ((len(batch),), (len(batch), 1)):
                raise ValueError("Expected one ONNX logit per document")
            scores.extend(float(logit) for logit in logits.reshape(-1))
        return scores

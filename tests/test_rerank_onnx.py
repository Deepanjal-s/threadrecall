import importlib.util
import sys
from types import SimpleNamespace

import pytest

from threadrecall.rerank import CrossEncoderReranker, NoopReranker, make_reranker
from threadrecall.rerank_onnx import OnnxCrossEncoderReranker


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        (set(), NoopReranker),
        ({"onnxruntime", "tokenizers"}, NoopReranker),
        ({"onnxruntime", "sentence_transformers"}, CrossEncoderReranker),
        ({"onnxruntime", "tokenizers", "huggingface_hub"}, OnnxCrossEncoderReranker),
        (
            {"onnxruntime", "tokenizers", "huggingface_hub", "sentence_transformers"},
            OnnxCrossEncoderReranker,
        ),
    ],
)
def test_factory_auto(monkeypatch, installed, expected):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: name in installed or None)
    assert isinstance(make_reranker(), expected)


def test_onnx_scoring_preserves_raw_logits_and_input_order(monkeypatch):
    tokenized = []

    def encode_batch(pairs):
        tokenized.append(pairs)
        return [
            SimpleNamespace(ids=[int(document)], attention_mask=[1], type_ids=[0])
            for _, document in pairs
        ]

    class FakeLogits:
        def __init__(self, values):
            self.values = values
            self.shape = (len(values), 1)

        def reshape(self, size):
            assert size == -1
            return self.values

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name=name) for name in ("input_ids", "attention_mask")]

        def run(self, outputs, feed):
            assert outputs == ["logits"]
            assert feed.keys() == {"input_ids", "attention_mask"}
            return [FakeLogits([raw_logits[row[0]] for row in feed["input_ids"]])]

    def asarray(rows, *, dtype):
        assert dtype == "int64"
        return rows

    raw_logits = {0: -8.25, 1: 0.125, 2: 11.5}
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(asarray=asarray))
    reranker = OnnxCrossEncoderReranker(batch_size=2)
    monkeypatch.setattr(
        reranker, "_load", lambda: (SimpleNamespace(encode_batch=encode_batch), FakeSession())
    )

    assert reranker.score("query", [], []) == []
    assert reranker.score("query", ["0", "1", "2"], [9.0, 9.0, 9.0]) == [-8.25, 0.125, 11.5]
    assert tokenized == [[("query", "0"), ("query", "1")], [("query", "2")]]

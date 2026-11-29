"""Time warm CPU ONNX scoring over 20 queries with 30 candidates each."""
import argparse
from importlib.util import find_spec
from math import ceil
from statistics import median
from time import perf_counter


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Local ONNX file or export directory")
    args = parser.parse_args()
    if not all(find_spec(name) for name in ("onnxruntime", "tokenizers", "huggingface_hub")):
        print('Install the ONNX extra with: python -m pip install -e ".[onnx]"')
        return

    from huggingface_hub.errors import LocalEntryNotFoundError

    from threadrecall.rerank_onnx import OnnxCrossEncoderReranker

    reranker = OnnxCrossEncoderReranker(args.model, local_files_only=True)
    documents = [
        f"Project {index} records meeting notes, decisions, owners, and deadlines."
        for index in range(30)
    ]
    queries = [f"What deadlines did we set for project {index}?" for index in range(20)]
    keyword_scores = [0.0] * len(documents)
    try:
        reranker.score(queries[0], documents, keyword_scores)
    except LocalEntryNotFoundError:
        parser.error("MiniLM ONNX files are missing from the cache. Supply --model PATH.")

    timings = []
    for query in queries:
        start = perf_counter()
        reranker.score(query, documents, keyword_scores)
        timings.append((perf_counter() - start) * 1000)

    p90 = sorted(timings)[ceil(0.9 * len(timings)) - 1]
    print(f"ONNX CPU (30 candidates x 20 queries): median {median(timings):.2f} ms, p90 {p90:.2f} ms")


if __name__ == "__main__":
    main()

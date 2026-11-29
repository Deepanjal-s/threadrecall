# threadrecall

threadrecall is a precision-first long-term memory layer for small and local LLMs. It stores chat messages in SQLite and supplies a short, dated excerpt to your model. Keep the live conversation in your application prompt alongside the retrieved excerpt.

BM25 retrieves up to 30 keyword matches. The optional MiniLM-L-6 cross-encoder re-scores them. Logit-scoring rerankers give user turns a +3 prior unless the query refers to the assistant's earlier output. Recall selects up to five distinct exchanges by default. An exchange includes the best matching message and its adjacent user or assistant partner in the same session, when present.

On 479 LongMemEval questions, the benchmark's top-five configuration reached **66.2% judged answer accuracy** versus **62.0%** for filling the matched 8k budget with the full ranking. Both arms used the same ranking and kept reply partners. The benchmark implementation used ai-chat-memory keyword search. [Precision-limited packing results](https://github.com/Deepanjal-s/memory-recall-bench/blob/main/results/README.md#precision-limited-packing-fewer-better-hits-answer-better-all-479-kaggle-gpu)

## Quickstart

```sh
python -m pip install -e .
threadrecall --db chat.sqlite3 add s1 user "My dog is named Pepper." --created-at 2025-01-01
threadrecall --db chat.sqlite3 add s1 assistant "I'll remember Pepper." --created-at 2025-01-01
threadrecall --db chat.sqlite3 recall "What is my dog's name?"
```

Keep passing your existing SQLite file with `--db` or to `Memory`. When `--db` is omitted, the CLI uses `threadrecall.sqlite3` in the current directory. If that file is absent and `leanmem.sqlite3` exists there, the CLI opens the existing file in place.

These commands install from a local checkout using the Hatchling build backend. The wheel contains the threadrecall package and CLI. The benchmark adapter and evaluation scripts run from the checkout. The installed core has no third-party runtime dependencies. Install the optional model extra to enable learned scoring. The first scored query loads the model and downloads weights if they are missing from the local cache. [MiniLM model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)

```sh
python -m pip install -e ".[rerank]"
threadrecall --db chat.sqlite3 --rerank recall "What is my dog's name?"
```

```python
from contextlib import closing
from threadrecall import CrossEncoderReranker, Memory

with closing(Memory("chat.sqlite3", reranker=CrossEncoderReranker())) as memory:
    memory.remember("s1", "user", "My dog's name is Pepper.", "2025-01-01")
    hits = memory.recall("What is my dog's name?")
    prompt_context = memory.context("What is my dog's name?")
```

For CPU-only ONNX scoring, install `python -m pip install -e ".[onnx]"` and pass `threadrecall.rerank.make_reranker("auto")` as the `Memory` reranker. The factory prefers ONNX, then sentence-transformers, then BM25.
ONNX fetches the MiniLM export and tokenizer on first use. For local files, pass `threadrecall.rerank_onnx.OnnxCrossEncoderReranker(model_path=...)` an ONNX file beside `tokenizer.json` or an export directory.
Run `python scripts/bench_rerank.py --model PATH` to time a local export, or omit `--model` to use a cached export.

Each recall hit has a `message` and a final `score`. Use `exchanges()` to include reply partners or `context()` to render them as dated text. The default `NoopReranker` uses BM25 scores.

With a logit-scoring reranker, `recall()`, `exchanges()`, and `context()` default to a six-point window below the best final score (logit plus any user prior). When there are matches, they keep at least the best exchange and at most `k` distinct exchanges (default 20 with a margin, matching the tested setup; 5 without one), including ties at the cutoff if space permits. Pass `margin=4.0` to set a query-specific window in the active scorer's units, or set `Memory(..., default_margin=None)` for fixed-`k` selection. Keyword-only recall defaults to fixed-`k` selection.

On LongMemEval_s with one 4B reader (Qwen3-4B-Instruct-2507), the separate benchmark experiment's six-point window with a 20-hit cap reached **68.3% judged answer accuracy** versus **66.2%** for fixed top five. The paired result against top five was inconclusive (35 wins, 25 losses, p=0.25). Against full 8k context, it had 61 wins and 31 losses (p=0.002). [Benchmark adaptive cut](https://github.com/Deepanjal-s/memory-recall-bench/blob/92f110b/results/README.md#precision-limited-packing-fewer-better-hits-answer-better-all-479-kaggle-gpu)

```sh
threadrecall --db chat.sqlite3 --rerank recall "What is my dog's name?" -k 20 --margin 6
```

Dates and timestamps use ISO 8601. Threadrecall treats naive timestamps and date-only values as UTC and converts offset-aware timestamps to UTC. Each context line includes its message's UTC date and session ID. Reply pairing follows insertion order within a session. Deleting a message leaves a gap. When upgrading an older database, a missing message ID may conservatively leave a gap in multiple sessions.

## Dense candidate retrieval (optional)

Pass an embedder to `Memory` to opt in. Install the existing ONNX extra with
`pip install "threadrecall[onnx]"`.

```python
from threadrecall import Memory, OnnxEmbedder

memory = Memory("memory.db", embedder=OnnxEmbedder())
hits = memory.recall("How did we fix the car?", candidates=30)
memory.close()
```

The first search with stored messages loads the CPU ONNX export of
BAAI/bge-small-en-v1.5. It uses CLS pooling and L2 normalization, with the
model's retrieval instruction added to queries. Use
`OnnxEmbedder(local_files_only=True)` to use files already in the Hugging Face
cache. [BGE model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

Threadrecall embeds missing messages on demand and caches their vectors in SQLite
by message ID and model name. Forgetting a message removes all its cached
vectors. Each search combines the top `candidates` results from BM25 and a
brute-force cosine scan using reciprocal rank fusion. The reranker receives
the combined list, which can contain up to twice `candidates` entries.
BM25 alone is the default candidate source. The evaluation reports hybrid
retrieval recall, answer accuracy, and history embedding cost. [Hybrid evaluation](eval/README.md#hybrid-candidates-bge-small--bm25-same-re-ranker-all-479-2026-11-29)

## MCP over stdio

Install `python -m pip install -e ".[mcp,rerank]"` in your environment. Add this entry to Claude Desktop's MCP configuration, or use the same command and arguments in an MCP-capable client connected to Ollama. Replace the paths with absolute paths on your machine.

```json
{
  "mcpServers": {
    "threadrecall": {
      "command": "C:/path/to/venv/Scripts/threadrecall.exe",
      "args": ["--db", "C:/path/to/chat.sqlite3", "--rerank", "serve"]
    }
  }
}
```

The server exposes `remember`, `recall`, and `forget` and keeps one shared memory instance for the server lifetime. Use `--db :memory:` for an ephemeral session. The `recall` tool accepts optional `k` and `margin` arguments. For a keyword-only server, install `.[mcp]` and omit `--rerank` from the arguments.

## Run with memory-recall-bench

With both projects importable, run from the threadrecall repository root. The adapter defaults to MiniLM and uses the benchmark's token counts to pack up to five distinct exchanges that fit the budget. It returns original benchmark message IDs in conversation order.

```python
from integrations.mrb_adapter import ThreadrecallAdapter
from memory_recall_bench.datasets import load_longmemeval
from memory_recall_bench.runner import run, summarize

adapter = ThreadrecallAdapter()
try:
    conversations = load_longmemeval("longmemeval_s_cleaned.json")
    results = run([adapter], conversations, [2048, 8192])
    print(summarize(results))
finally:
    adapter.close()
```

## Honest limits

- The reported accuracy comparison used one 4B reader, Qwen3-4B-Instruct-2507, on LongMemEval. The same model judged answers. The result comes from the benchmark experiment.
- A keyword first pass can miss paraphrases, and a five-exchange cap can omit evidence for questions spanning multiple sessions.
- The core caches its in-process BM25 index and rebuilds it after the database changes. Applications with hard token ceilings should apply their own token budget.


Known limit: do not run an older (v0, unreleased) copy of leanmem against the same database file as this
version; its writes would get no turn index and could pair the wrong reply.

## Verified on a laptop (2026-11-29)
Intel laptop CPU (family 6 model 142, 8 threads), ONNX MiniLM re-ranker: scoring 30 candidates takes a median
162 ms (p90 169 ms, `scripts/bench_rerank.py`). `scripts/mcp_e2e.py --rerank` runs a real MCP client against
`threadrecall serve`. If the first model download hangs, set `HF_HUB_DISABLE_XET=1`.

Use the hybrid option together with a re-ranker. Without one, the keyword and embedding ranks are only fused,
and small stores often tie (seen on a 3-message test with real bge-small: the right message had the highest
cosine, 0.78, but lost a fusion tie; with the MiniLM re-ranker it ranked first).

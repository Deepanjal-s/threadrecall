# leanmem

leanmem is a precision-first long-term memory layer for small and local LLMs. It stores chat messages in SQLite and supplies a short, dated excerpt to your model. Keep the live conversation in your application prompt alongside the retrieved excerpt.

BM25 retrieves up to 30 keyword matches. The optional MiniLM-L-6 cross-encoder re-scores them, then user turns receive a +3 prior unless the query asks what the assistant said or recommended. By default, leanmem keeps the best five hits, includes their adjacent user/assistant reply partners from the same session, deduplicates, and renders the messages chronologically.

On 479 LongMemEval questions, the benchmark's top-five configuration reached **66.2% judged answer accuracy** versus **62.0%** for filling the matched 8k budget with the full ranking. Both arms used the same ranking and kept reply partners. The benchmark implementation used ai-chat-memory keyword search. [Precision-limited packing results](https://github.com/Deepanjal-s/memory-recall-bench/blob/main/results/README.md#precision-limited-packing-fewer-better-hits-answer-better-all-479-kaggle-gpu)

## Quickstart

```sh
python -m pip install -e .
leanmem --db chat.sqlite3 add s1 user "My dog is named Pepper." --created-at 2025-01-01
leanmem --db chat.sqlite3 add s1 assistant "I'll remember Pepper." --created-at 2025-01-01
leanmem --db chat.sqlite3 recall "What is my dog's name?"
```

The core uses the standard library. Install the optional model extra to enable learned scoring. The first scored query loads the model and downloads weights if they are missing from the local cache. [MiniLM model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)

```sh
python -m pip install -e ".[rerank]"
leanmem --db chat.sqlite3 --rerank recall "What is my dog's name?"
```

```python
from contextlib import closing
from leanmem import CrossEncoderReranker, Memory

with closing(Memory("chat.sqlite3", reranker=CrossEncoderReranker())) as memory:
    memory.remember("s1", "user", "My dog's name is Pepper.", "2025-01-01")
    hits = memory.recall("What is my dog's name?")
    prompt_context = memory.context("What is my dog's name?")
```

For CPU-only ONNX scoring, install `python -m pip install -e ".[onnx]"` and pass `leanmem.rerank.make_reranker("auto")` as the `Memory` reranker. The factory prefers ONNX, then sentence-transformers, then BM25.
ONNX fetches the MiniLM export and tokenizer on first use. For local files, pass `leanmem.rerank_onnx.OnnxCrossEncoderReranker(model_path=...)` an ONNX file beside `tokenizer.json` or an export directory.
Run `python scripts/bench_rerank.py --model PATH` to time a local export, or omit `--model` to use a cached export.

Each recall hit has a `message` and a final `score`. Use `context()` to include reply partners and date headers. The default `NoopReranker` uses BM25 scores and the same role prior.

## MCP over stdio

Install `python -m pip install -e ".[mcp,rerank]"` in your environment. Add this entry to Claude Desktop's MCP configuration, or use the same command and arguments in an MCP-capable client connected to Ollama. Replace the paths with absolute paths on your machine.

```json
{
  "mcpServers": {
    "leanmem": {
      "command": "C:/path/to/venv/Scripts/leanmem.exe",
      "args": ["--db", "C:/path/to/chat.sqlite3", "--rerank", "serve"]
    }
  }
}
```

The server exposes `remember`, `recall`, and `forget`. For a keyword-only server, install `.[mcp]` and omit `--rerank` from the arguments.

## Run with memory-recall-bench

With both projects importable, run from the leanmem repository root. The adapter defaults to MiniLM and uses the benchmark's token counts to fit whole exchanges from the top five. It returns original benchmark message IDs in conversation order.

```python
from integrations.mrb_adapter import LeanmemAdapter
from memory_recall_bench.datasets import load_longmemeval
from memory_recall_bench.runner import run, summarize

adapter = LeanmemAdapter()
try:
    conversations = load_longmemeval("longmemeval_s_cleaned.json")
    results = run([adapter], conversations, [2048, 8192])
    print(summarize(results))
finally:
    adapter.close()
```

## Honest limits

- The reported accuracy comparison used one 4B reader, Qwen3-4B-Instruct-2507, on LongMemEval. The same model judged answers. The result comes from the benchmark experiment.
- A keyword first pass can miss paraphrases, and a five-hit cap can omit evidence for questions spanning multiple sessions.
- The core builds a BM25 index from SQLite on each query. Its hit cap limits message counts, so applications with hard token ceilings should apply their own token budget.


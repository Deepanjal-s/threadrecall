# threadrecall

[![CI](https://github.com/Deepanjal-s/threadrecall/actions/workflows/ci.yml/badge.svg)](https://github.com/Deepanjal-s/threadrecall/actions/workflows/ci.yml)

threadrecall is a precision-first long-term memory layer for small and local LLMs. It stores chat messages in SQLite and supplies a short, dated excerpt to your model. Keep the live conversation in your application prompt alongside the retrieved excerpt.

## Install

Not on PyPI yet. From GitHub (Python 3.10+):

```sh
pip install "threadrecall-memory @ git+https://github.com/Deepanjal-s/threadrecall"
```

Choose an extra for the features you need.

| Extra | Install |
| --- | --- |
| Sentence Transformers reranking | `pip install "threadrecall-memory[rerank] @ git+https://github.com/Deepanjal-s/threadrecall"` |
| CPU-only ONNX reranking and embeddings | `pip install "threadrecall-memory[onnx] @ git+https://github.com/Deepanjal-s/threadrecall"` |
| MCP server | `pip install "threadrecall-memory[mcp] @ git+https://github.com/Deepanjal-s/threadrecall"` |

BM25 retrieves up to 30 keyword matches. The optional MiniLM-L-6 cross-encoder re-scores them. Logit-scoring rerankers give user turns a +3 prior unless the query refers to the assistant's earlier output. With keyword search alone, recall selects up to five distinct exchanges. With a logit-scoring reranker, it keeps exchanges within six points of the best score, up to 20. An exchange includes the best matching message and its adjacent user or assistant partner in the same session, when present.

In this package's own run on 479 LongMemEval questions with Qwen3-4B as reader and judge, the six-point window scored **69.5%** and a fixed five exchanges **65.3%** (42 vs 22 questions; unadjusted p=0.017, one of three comparisons). [Evaluation notes](https://github.com/Deepanjal-s/threadrecall/blob/main/eval/README.md)

The comparison with filling the context budget comes from a separate benchmark, not from this package's code. On the same 479 questions, its top-five configuration reached **66.2% judged answer accuracy** versus **62.0%** for filling the matched 8k budget with the full ranking (53 vs 33 questions; exploratory, unadjusted p=0.04, not significant after correcting for the four comparisons in that sweep). Both arms used the same ranking and kept reply partners. A score-relative cut (`margin=6`) reached 68.3% (61 vs 31 against the full ranking, p=0.002). The benchmark implementation used ai-chat-memory keyword search. [Precision-limited packing results](https://github.com/Deepanjal-s/memory-recall-bench/blob/main/results/README.md#precision-limited-packing-fewer-better-hits-answer-better-all-479-kaggle-gpu)

This result does not carry over to every dataset. In a preregistered replication on LoCoMo (1,527 questions, same reader), filling the budget scored **64.4%**, against **60.2%** for the six-point window and **57.6%** for the top five. Shortening the LongMemEval histories from about 122k to 10k tokens also reduced the six-point window's lead from 6.3 to 1.3 points. Measure answer accuracy on your own conversations before choosing a cap.

## Import your ChatGPT or Claude chats

```sh
threadrecall --db chat.sqlite3 import chatgpt-export.zip
threadrecall --db chat.sqlite3 recall "Which train did I book?" --tokens 1000
```

A chat history is mostly long replies, and later questions rarely need them word for word. What you wrote yourself is only
about an eighth of the text, but it holds almost everything that is asked later. So the import stores:

| Message | What is stored |
| --- | --- |
| What you write | all of it, up to 400 words |
| A short answer of yours, such as "yes" | the answer together with the question of the AI |
| A long reply of the AI | an outline of up to 60 words: the first sentence and the start of the list items, headings and code. Up to 25 rare words are added for the search only |
| A reply of up to 25 words | all of it |
| Small talk, or a message that you sent twice in the same chat | nothing |

Import a newer export whenever you like. Only the chats that changed are read again, an older export removes nothing, and
messages that you added or deleted yourself stay that way. If you edited a message in the chat, its last version counts.
Pictures, files and canvas documents are not read. `--everything` stores the messages in full, and a chat that was stored
like this stays complete.

`--tokens` fills the given space with the best match first, then your own messages, then the replies. In Python the same is
`Memory(...).import_chats("chatgpt-export.zip")` and `memory.context(question, max_tokens=1000)`.

**What it costs and what it brings.** On 359 questions of LongMemEval that were not used to choose the settings, the import stores
**36% of the text**, and for 94 of 100 questions the answer is still in the memory. With `--tokens 1000` the prompt holds
all needed messages for 72 of 100 questions, against 77 when everything is stored; with 4,000 tokens it is 86 against 88.
The loss is in questions about the exact words of an AI reply. On all other questions both find the same number at 1,000 tokens.
With the search of the page, a small model (Qwen3 4B) then answered them with 1,000 tokens: 62 of 100 correct from the stored text alone, 67 if the original
replies are at hand, 67 when everything is stored. [How it was measured](https://github.com/Deepanjal-s/threadrecall/blob/main/eval/README.md#what-to-store-a-third-of-the-text-359-questions-2026-12-24)

**The page.** [web/index.html](https://github.com/Deepanjal-s/threadrecall/blob/main/web/index.html) does the same in your browser, without installing anything. Download the file,
open it and drop your export on it: it marks what is stored, shows the reason for every message, lets you change a
decision, and turns a question into a short prompt for any AI. Your chats stay on your computer.

## Quickstart

```sh
threadrecall --db chat.sqlite3 add s1 user "My dog is named Pepper." --created-at 2025-01-01
threadrecall --db chat.sqlite3 add s1 assistant "I'll remember Pepper." --created-at 2025-01-01
threadrecall --db chat.sqlite3 recall "What is my dog's name?"
```

When `--db` is omitted, the CLI defaults to `threadrecall.sqlite3` in the current directory.

The installed core has no third-party runtime dependencies. With the `rerank` extra installed, the first scored query loads the model and downloads weights if they are missing from the local cache. [MiniLM model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)

```sh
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

For CPU-only ONNX scoring, install the `onnx` extra and pass `threadrecall.rerank.make_reranker("auto")` as the `Memory` reranker. The factory prefers ONNX, then sentence-transformers, then BM25.
ONNX fetches the MiniLM export and tokenizer on first use. For local files, pass `threadrecall.rerank_onnx.OnnxCrossEncoderReranker(model_path=...)` an ONNX file beside `tokenizer.json` or an export directory.

Each recall hit has a `message` and a final `score`. Use `exchanges()` to include reply partners or `context()` to render them as dated text. The default `NoopReranker` uses BM25 scores.

With a logit-scoring reranker, `recall()`, `exchanges()`, and `context()` default to a six-point window below the best final score (logit plus any user prior). When there are matches, they keep at least the best exchange and at most `k` distinct exchanges (default 20 with a margin, matching the tested setup; 5 without one), including ties at the cutoff if space permits. Pass `max_tokens=1000` to take the best exchanges until the text of `context()` fills that space (about four letters per token; the message that matches best is always there, cut if it is too long). Pass `margin=4.0` to set a query-specific window in the active scorer's units, or set `Memory(..., default_margin=None)` for fixed-`k` selection. Keyword-only recall defaults to fixed-`k` selection.

On LongMemEval_s with one 4B reader (Qwen3-4B-Instruct-2507), the separate benchmark experiment's six-point window with a 20-hit cap reached **68.3% judged answer accuracy** versus **66.2%** for fixed top five. The paired result against top five was inconclusive (35 wins, 25 losses, p=0.25). Against full 8k context, it had 61 wins and 31 losses (p=0.002). [Benchmark adaptive cut](https://github.com/Deepanjal-s/memory-recall-bench/blob/92f110b/results/README.md#precision-limited-packing-fewer-better-hits-answer-better-all-479-kaggle-gpu)

```sh
threadrecall --db chat.sqlite3 --rerank recall "What is my dog's name?" -k 20 --margin 6
```

Dates and timestamps use ISO 8601. Threadrecall treats naive timestamps and date-only values as UTC and converts offset-aware timestamps to UTC. In the text of `context()`, every message starts with its UTC date and session ID, and its further lines are indented. Reply pairing follows insertion order within a session. Deleting a message leaves a gap. When upgrading an older database, a missing message ID may conservatively leave a gap in multiple sessions.

## Dense candidate retrieval (optional)

Install the `onnx` extra and pass an embedder to `Memory` to opt in.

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
retrieval recall, answer accuracy, and history embedding cost. [Hybrid evaluation](https://github.com/Deepanjal-s/threadrecall/blob/main/eval/README.md#hybrid-candidates-bge-small--bm25-same-re-ranker-all-479-2026-11-29)

## MCP over stdio

Install with `pip install "threadrecall-memory[mcp,rerank] @ git+https://github.com/Deepanjal-s/threadrecall"` in your environment. Add this entry to Claude Desktop's MCP configuration, or use the same command and arguments in an MCP-capable client connected to Ollama. Replace the paths with absolute paths on your machine.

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

The server exposes `remember`, `recall`, and `forget` and keeps one shared memory instance for the server lifetime. Use `--db :memory:` for an ephemeral session. The `recall` tool accepts optional `k`, `margin` and `max_tokens` arguments. For a keyword-only server, install only the `mcp` extra and omit `--rerank` from the arguments.

## Migrating from leanmem

Keep using your existing SQLite file by passing its path with `--db` or to `Memory`. If you omit `--db` and `threadrecall.sqlite3` is absent, the CLI opens `leanmem.sqlite3` in the current directory if it exists.

Avoid using an older, unreleased v0 copy of leanmem against the same database. Its writes omit turn indexes, which can cause incorrect reply pairing.

## Run with memory-recall-bench (checkout only)

The `mrb` adapter and benchmark scripts under `scripts/` and `eval/` require a repository checkout. With both projects importable, run from the threadrecall repository root. The adapter defaults to MiniLM and uses the benchmark's token counts to pack up to five distinct exchanges that fit the budget. It returns original benchmark message IDs in conversation order.

Run `python scripts/bench_rerank.py --model PATH` from the checkout to time a local export, or omit `--model` to use a cached export.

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
- The storing rule of the import loses the answer to about 6 of 100 questions, mostly questions about the exact words of an AI reply. Use `--everything` if you need those. It was measured on one dataset, whose questions are mostly about things the person said.
- A keyword first pass can miss paraphrases, and a five-exchange cap can omit evidence for questions spanning multiple sessions.
- The core caches its in-process BM25 index and rebuilds it after the database changes. `max_tokens` is an estimate, so applications with hard token ceilings should count with their own tokenizer.


## Verified on a laptop (2026-11-29, checkout only)
Intel laptop CPU (family 6 model 142, 8 threads), ONNX MiniLM re-ranker: scoring 30 candidates takes a median
162 ms (p90 169 ms, `scripts/bench_rerank.py`). `scripts/mcp_e2e.py --rerank` runs a real MCP client against
`threadrecall serve`. If the first model download hangs, set `HF_HUB_DISABLE_XET=1`.

Use the hybrid option together with a re-ranker. Without one, the keyword and embedding ranks are only fused,
and small stores often tie (seen on a 3-message test with real bge-small: the right message had the highest
cosine, 0.78, but lost a fusion tie; with the MiniLM re-ranker it ranked first).

# Changelog

## Unreleased

- `threadrecall import` reads a ChatGPT or Claude export and stores what helps
  later: your own words in full, a short answer with its question, long replies
  as an outline, no small talk. Importing a newer export only touches the chats
  that changed, and an older one removes nothing.
- `--tokens` and `max_tokens` fill a given space with the best exchanges.
- A page in `web/` does the same in the browser and shows every decision.

## 0.1.0

- The package is called `threadrecall-memory`, because the name `threadrecall`
  is too close to an existing package on PyPI. It is not uploaded there yet. The
  command and import name stay `threadrecall`.
- ISO 8601 timestamps are read the same way on Python 3.10 and later versions.
- SQLite-backed chat memory with a Python API and CLI for storing, recalling,
  and deleting messages. Existing leanmem databases can still be opened.
- BM25 keyword recall with reply pairing and dated prompt excerpts. Optional
  MiniLM reranking supports fixed-count and score-relative selection.
- Optional ONNX embeddings combine dense and keyword candidates via reciprocal
  rank fusion and cache message vectors in SQLite.
- Optional MCP server over stdio exposes remember, recall, and forget.
- The checkout includes an Ollama example, a memory-recall-bench adapter, and
  [evaluation notes](https://github.com/Deepanjal-s/threadrecall/blob/main/eval/README.md).

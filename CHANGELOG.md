# Changelog

## 0.1.0

- Published on PyPI as `threadrecall-memory`, because the name `threadrecall`
  is too close to an existing package. The command and import name stay `threadrecall`.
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

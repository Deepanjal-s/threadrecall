"""Expose local memory as MCP tools over stdio."""
from pathlib import Path

from .memory import Memory
from .rerank import Reranker


def create_server(path: str | Path, reranker: Reranker | None = None):
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("Install threadrecall[mcp] to run the MCP server") from exc

    server = FastMCP("threadrecall")
    memory = Memory(path, reranker)

    @server.tool()
    def remember(session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        """Store a message and return its ID."""
        return memory.remember(session_id, role, content, created_at)

    @server.tool()
    def recall(
        query: str, k: int | None = None, margin: float | None = None, max_tokens: int | None = None,
    ) -> str:
        """Search the person's earlier chats and return dated excerpts.

        Use it when a question refers to something from before, or to the person's own plans, facts or preferences.
        max_tokens limits the size of the answer, for example 1000.
        """
        if k is not None and k < 1:
            raise ValueError("k must be >= 1")
        if max_tokens is not None and max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        return memory.context(query, k=k, margin=margin, max_tokens=max_tokens)

    @server.tool()
    def forget(message_id: int) -> bool:
        """Delete a message by its ID and report whether it existed."""
        return memory.forget(message_id)

    return server


def serve(path: str | Path, reranker: Reranker | None = None) -> None:
    if reranker is not None:
        # Load the model before stdio starts: loading native libraries during a request hung the
        # first recall on Windows (seen with onnxruntime, 2026-11-29).
        reranker.score("warmup", ["warmup"], [0.0])
    create_server(path, reranker).run(transport="stdio")

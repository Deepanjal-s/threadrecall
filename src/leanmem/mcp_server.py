"""Expose local memory as MCP tools over stdio."""
from contextlib import closing
from pathlib import Path

from .memory import Memory
from .rerank import Reranker


def create_server(path: str | Path, reranker: Reranker | None = None):
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("Install leanmem[mcp] to run the MCP server") from exc

    server = FastMCP("leanmem")

    @server.tool()
    def remember(session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        """Store a message and return its ID."""
        with closing(Memory(path, reranker)) as memory:
            return memory.remember(session_id, role, content, created_at)

    @server.tool()
    def recall(query: str, k: int = 5) -> str:
        """Retrieve dated conversation excerpts relevant to the query."""
        with closing(Memory(path, reranker)) as memory:
            return memory.context(query, k=k)

    @server.tool()
    def forget(message_id: int) -> bool:
        """Delete a message by its ID and report whether it existed."""
        with closing(Memory(path, reranker)) as memory:
            return memory.forget(message_id)

    return server


def serve(path: str | Path, reranker: Reranker | None = None) -> None:
    create_server(path, reranker).run(transport="stdio")


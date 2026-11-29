from concurrent.futures import ThreadPoolExecutor
from types import ModuleType

import pytest

from threadrecall import mcp_server


def test_mcp_keeps_one_thread_safe_in_memory_store(monkeypatch):
    class FakeFastMCP:
        def __init__(self, name):
            self.tools = {}

        def tool(self):
            def register(function):
                self.tools[function.__name__] = function
                return function
            return register

    import sys

    for name in ("mcp", "mcp.server", "mcp.server.fastmcp"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    sys.modules["mcp.server.fastmcp"].FastMCP = FakeFastMCP

    with ThreadPoolExecutor(max_workers=4) as pool:
        tools = pool.submit(mcp_server.create_server, ":memory:").result().tools
        ids = list(pool.map(lambda i: tools["remember"]("s", "user", f"pantry item {i}"), range(20)))
        assert len(set(ids)) == 20
        assert pool.submit(tools["recall"], "pantry", 20).result().count("pantry item") == 20
        assert pool.submit(tools["forget"], ids[0]).result()
        assert pool.submit(tools["recall"], "pantry", 20, 0.0).result().count("pantry item") == 19

    with pytest.raises(ValueError, match="role must be"):
        tools["remember"]("s", "invalid", "pantry")
    with pytest.raises(ValueError, match="created_at must be"):
        tools["remember"]("s", "user", "pantry", "2025-02-30")
    with pytest.raises(ValueError, match="k must be >= 1"):
        tools["recall"]("pantry", 0)

    assert "pantry item" in tools["recall"]("pantry")  # k omitted: default cap

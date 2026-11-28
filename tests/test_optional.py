import pytest

from leanmem.mcp_server import create_server


def test_mcp_tool_registration(tmp_path):
    pytest.importorskip("mcp.server.fastmcp")
    import asyncio

    server = create_server(tmp_path / "mcp.sqlite3")
    tools = asyncio.run(server.list_tools())
    assert {tool.name for tool in tools} == {"remember", "recall", "forget"}


import pytest

from threadrecall.mcp_server import create_server


def test_mcp_tool_registration(tmp_path):
    pytest.importorskip("mcp.server.fastmcp")
    import asyncio

    server = create_server(tmp_path / "mcp.sqlite3")
    tools = asyncio.run(server.list_tools())
    assert {tool.name for tool in tools} == {"remember", "recall", "forget"}



def test_builtin_reranker_score_scales():
    from threadrecall.rerank import CrossEncoderReranker, NoopReranker
    from threadrecall.rerank_onnx import OnnxCrossEncoderReranker

    assert NoopReranker.logit_scale is False
    assert CrossEncoderReranker.logit_scale is True
    assert OnnxCrossEncoderReranker.logit_scale is True

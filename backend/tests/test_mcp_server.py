import asyncio
import json
from unittest.mock import patch

import pytest

pytest.importorskip("mcp")

from src.adapters.mcp.server import build_server

EXPECTED_TOOLS = {
    "list_papers", "get_paper_outline", "read_section", "search_paper",
    "explain_passage", "compare_papers", "knowledge_graph", "list_agents",
}


def _payload(result):
    if getattr(result, "structured_content", None):
        return result.structured_content
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_mcp_server_exposes_all_tools():
    server = build_server()
    tools = asyncio.run(server.list_tools())
    assert EXPECTED_TOOLS <= {t.name for t in tools}


def test_mcp_list_agents_tool_returns_registry():
    server = build_server()
    result = asyncio.run(server.call_tool("list_agents", {}))
    payload = _payload(result)
    assert "explanation" in [a["name"] for a in payload["agents"]]


@patch("src.domain.services.paper_library.list_papers",
       return_value=[{"session_id": 4, "title": "Paper", "parsed": True}])
def test_mcp_list_papers_tool(_mock):
    server = build_server()
    payload = _payload(asyncio.run(server.call_tool("list_papers", {"limit": 5})))
    assert payload["papers"][0]["session_id"] == 4

"""
ResearchMind MCP Server.

Publishes the ResearchMind tool layer over the Model Context Protocol, so MCP
clients (Claude Desktop, Claude Code, IDE agents) can browse the paper library,
search and read papers, run the swarm on a passage, compare papers and pull the
cross-paper knowledge graph.

Run from the ``backend`` directory:

    python -m src.adapters.mcp.server                       # stdio (default)
    python -m src.adapters.mcp.server --transport streamable-http --port 8002

or from anywhere, by path (what MCP client configs should use):

    python /path/to/ResearchMind/backend/src/adapters/mcp/server.py

It needs the same PostgreSQL / Redis / Qdrant settings as the API (read from .env).
"""

import argparse
import contextlib
import os
import sys
from typing import List, Optional

# Make ``src`` importable when this file is run by path from any working directory
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "../../../../.env"))
load_dotenv()

from src.domain.services import research_tools  # noqa: E402

INSTRUCTIONS = (
    "ResearchMind is a scientific-paper reading workspace. Each paper lives in a research "
    "session identified by session_id. Start with list_papers, then use get_paper_outline, "
    "read_section or search_paper to read a paper. explain_passage runs the multi-agent swarm "
    "on a passage; compare_papers and knowledge_graph work across several papers."
)


def build_server():
    """Creates the MCP server with every ResearchMind tool registered."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer(name="researchmind", instructions=INSTRUCTIONS, version="2.0.0")

    @server.tool(description="List the papers in the ResearchMind library (newest first).")
    def list_papers(limit: int = 50) -> dict:
        return research_tools.list_papers(limit=limit)

    @server.tool(description="Section names of a paper with a short preview of each section.")
    def get_paper_outline(session_id: int) -> dict:
        return research_tools.get_paper_outline(session_id)

    @server.tool(description="Full text of one section of a paper, matched by name.")
    def read_section(session_id: int, section: str) -> dict:
        return research_tools.read_section(session_id, section)

    @server.tool(description="Find the passages of a paper most relevant to a query.")
    def search_paper(session_id: int, query: str, top_k: int = 5) -> dict:
        return research_tools.search_paper(session_id, query, top_k=top_k)

    @server.tool(description=(
        "Explain a passage with the ResearchMind agent swarm. selection_type is one of "
        "text, paragraph, equation, figure, table, citation."
    ))
    async def explain_passage(session_id: int, text: str, selection_type: str = "text") -> dict:
        return await research_tools.explain_passage(session_id, text, selection_type)

    @server.tool(description="Comparative analysis of 2-5 papers, optionally around a focus question.")
    def compare_papers(session_ids: List[int], focus: Optional[str] = None) -> dict:
        return research_tools.compare_papers(session_ids, focus=focus)

    @server.tool(description="Cross-paper concept graph (papers, shared concepts, similarity).")
    def knowledge_graph(session_ids: Optional[List[int]] = None) -> dict:
        return research_tools.knowledge_graph(session_ids)

    @server.tool(description="List the swarm agents registered in ResearchMind, including plugins.")
    def list_agents() -> dict:
        return research_tools.list_agents()

    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="ResearchMind MCP server")
    parser.add_argument("--transport", choices=["stdio", "sse", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    args = parser.parse_args(argv)

    # Setup logs go to stderr: on the stdio transport, stdout carries the protocol.
    # (While serving, the MCP SDK itself diverts stray stdout writes to stderr.)
    with contextlib.redirect_stdout(sys.stderr):
        from src.domain.swarm.agent_registry import agent_registry
        agent_registry.load_plugins()
        server = build_server()

    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run(args.transport, host=args.host, port=args.port)

if __name__ == "__main__":
    main()

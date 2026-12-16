# Model Context Protocol (MCP) Integration

ResearchMind ships an MCP server ([server.py](../backend/src/adapters/mcp/server.py)), so MCP clients such as Claude Desktop, Claude Code or IDE agents can use the paper library as tools. It is built on the official Python SDK (`mcp>=2.3`, `MCPServer`).

The tool logic lives in [research_tools.py](../backend/src/domain/services/research_tools.py), plain functions shared with the REST API. The MCP server is a thin wrapper around them.

## Tools

| Tool | Arguments | Returns |
| :--- | :--- | :--- |
| `list_papers` | `limit=50` | Papers in the library (session id, title, parse status) |
| `get_paper_outline` | `session_id` | Section names with a 400-character preview |
| `read_section` | `session_id`, `section` | Full section text (case-insensitive; exact match first, then substring) |
| `search_paper` | `session_id`, `query`, `top_k=5` | Relevant passages (Qdrant vector search, falling back to keyword scoring) |
| `explain_passage` | `session_id`, `text`, `selection_type="text"` | Swarm explanation as Markdown, plus the agents that ran |
| `compare_papers` | `session_ids` (2–5), `focus?` | The comparative analysis described in [cross_paper_analysis.md](cross_paper_analysis.md) |
| `knowledge_graph` | `session_ids?` | Cross-paper concept graph |
| `list_agents` | none | Agents in the [Plugin Agent Registry](plugin_agent_registry.md) |

`explain_passage` runs the full selection pipeline. Its result is cached, and it is logged to the session's reading timeline like a selection made in the UI.

## Running

The server needs the same `.env` (PostgreSQL, Redis, Qdrant, LLM provider) as the API. Run it from `backend/`:

```bash
python -m src.adapters.mcp.server                                   # stdio (default)
python -m src.adapters.mcp.server --transport streamable-http --port 8002   # http://127.0.0.1:8002/mcp
```

Or use `make mcp` / `make mcp-http` from the repo root.

On stdio, startup logs go to stderr; while serving, the SDK diverts any stray `print()` output away from the protocol stream.

### Claude Desktop / Claude Code configuration

Point the client at the script by path. It adds `backend/` to `sys.path` itself, so the client's working directory does not matter:

```json
{
  "mcpServers": {
    "researchmind": {
      "command": "C:/path/to/ResearchMind/backend/venv/Scripts/python.exe",
      "args": ["C:/path/to/ResearchMind/backend/src/adapters/mcp/server.py"]
    }
  }
}
```

Claude Code: `claude mcp add researchmind -- C:/path/to/ResearchMind/backend/venv/Scripts/python.exe C:/path/to/ResearchMind/backend/src/adapters/mcp/server.py`

## Security

The streamable-HTTP transport has no authentication and binds to `127.0.0.1` by default. Do not expose it on a public interface without putting authentication in front of it, because `explain_passage` spends LLM credits.

Tests: [test_mcp_server.py](../backend/tests/test_mcp_server.py) checks tool registration and calls tools in-process. A stdio handshake (initialize, list tools, call `list_agents`) was also run against a real client.

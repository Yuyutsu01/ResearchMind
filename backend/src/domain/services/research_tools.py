"""
ResearchMind Tool Layer.

Plain Python functions that expose ResearchMind's capabilities with simple,
JSON-friendly arguments and results. The MCP server (src/adapters/mcp/server.py)
publishes these as MCP tools; keeping the logic here means it is shared with the
REST API and testable without an MCP client.
"""

import re
from typing import Dict, List, Optional

from src.adapters.db.postgres import execute_query
from src.domain.services import paper_library


def list_papers(limit: int = 50) -> Dict:
    """Every paper in the library (sessions with an attached PDF), newest first."""
    return {"papers": paper_library.list_papers(limit=limit)}


def get_paper_outline(session_id: int, preview_chars: int = 400) -> Dict:
    """Section names of one paper with a short preview of each."""
    paper = paper_library.load_paper(session_id)
    if paper is None:
        return {"error": f"No parsed paper found for session {session_id}."}
    return {
        "session_id": session_id,
        "title": paper.title,
        "sections": [
            {"name": name, "preview": text[:preview_chars], "characters": len(text)}
            for name, text in paper.sections.items()
        ],
    }


def read_section(session_id: int, section: str, max_chars: int = 8000) -> Dict:
    """Full text of one section. Matches the section name case-insensitively, exact name first."""
    paper = paper_library.load_paper(session_id)
    if paper is None:
        return {"error": f"No parsed paper found for session {session_id}."}
    wanted = section.strip().lower()
    names = list(paper.sections.keys())
    match = next((n for n in names if n.lower() == wanted), None) or next(
        (n for n in names if wanted in n.lower()), None
    )
    if match is None:
        return {"error": f"Section '{section}' not found.", "available_sections": names}
    return {"session_id": session_id, "section": match, "text": paper.sections[match][:max_chars]}


def search_paper(session_id: int, query: str, top_k: int = 5) -> Dict:
    """
    Finds the passages of a paper most relevant to ``query``.
    Uses the Qdrant vector index when it is available, otherwise keyword scoring.
    """
    top_k = max(1, min(int(top_k), 20))
    try:
        from src.adapters.db.qdrant import semantic_memory
    except Exception:
        semantic_memory = None

    if semantic_memory is not None:
        hits = semantic_memory.search(session_id, query, top_k=top_k)
        if hits:
            return {"session_id": session_id, "query": query, "method": "vector", "results": hits}

    rows = execute_query(
        "SELECT id, page, parent_id, text_content FROM paper_objects WHERE session_id = %s AND type = 'paragraph';",
        (session_id,),
        fetch=True,
    ) or []
    terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
    scored = []
    for row in rows:
        text = (row.get("text_content") or "")
        lowered = text.lower()
        score = sum(lowered.count(t) for t in terms)
        if score:
            scored.append((score, row))
    scored.sort(key=lambda x: -x[0])
    results = [
        {"text": r["text_content"], "source": r.get("parent_id"), "page": r.get("page"), "object_id": r.get("id"), "score": s}
        for s, r in scored[:top_k]
    ]
    return {"session_id": session_id, "query": query, "method": "keyword", "results": results}


async def explain_passage(session_id: int, text: str, selection_type: str = "text") -> Dict:
    """Runs the full swarm pipeline on a passage and returns the composed Markdown explanation."""
    from src.domain.swarm.orchestrator import swarm_orchestrator

    result = await swarm_orchestrator.process_selection(session_id, text, selection_type.upper())
    composer = result.get("composer") or {}
    return {
        "session_id": session_id,
        "selection_type": selection_type,
        "markdown": composer.get("composed_markdown", ""),
        "agents": [k for k in result.keys() if k not in {"composer", "telemetry", "conversation_id", "page_num", "error"}],
        "error": result.get("error"),
    }


def compare_papers(session_ids: List[int], focus: Optional[str] = None) -> Dict:
    """Comparative analysis of 2-5 papers."""
    from src.domain.services.paper_comparison import compare_sessions

    try:
        return compare_sessions(session_ids, focus=focus)
    except ValueError as e:
        return {"error": str(e)}


def knowledge_graph(session_ids: Optional[List[int]] = None) -> Dict:
    """Cross-paper concept graph for the given papers (default: the most recent parsed papers)."""
    from src.domain.services.knowledge_graph import build_graph_for_sessions

    return build_graph_for_sessions(session_ids or None)


def list_agents() -> Dict:
    """Swarm agents known to the Plugin Agent Registry, and any plugin load errors."""
    from src.domain.swarm.agent_registry import agent_registry

    return {"agents": agent_registry.list_specs(), "load_errors": agent_registry.load_errors}

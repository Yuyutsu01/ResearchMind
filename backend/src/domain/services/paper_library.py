"""
Paper Library: read-only access to every parsed paper across research sessions.

A "paper" is a session with an attached PDF whose layout objects were stored in
``paper_objects`` by the progressive ingestion worker. Cross-paper features
(knowledge graph, comparative analysis, MCP tools) read papers through here.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.adapters.db.postgres import execute_query


@dataclass
class PaperDocument:
    session_id: int
    title: str
    file_id: Optional[str]
    sections: Dict[str, str] = field(default_factory=dict)  # section name -> text, in reading order

    @property
    def full_text(self) -> str:
        return "\n\n".join(self.sections.values())

    @property
    def content_text(self) -> str:
        """Body text without bibliography sections, used for concept extraction."""
        return "\n\n".join(
            text for name, text in self.sections.items() if not is_reference_section(name)
        )

    def to_summary(self) -> Dict:
        return {
            "session_id": self.session_id,
            "title": self.title,
            "file_id": self.file_id,
            "sections": list(self.sections.keys()),
            "characters": len(self.full_text),
        }


REFERENCE_SECTION_NAMES = ("references", "bibliography", "works cited")


def is_reference_section(name: str) -> bool:
    lowered = (name or "").lower()
    return any(lowered.startswith(r) for r in REFERENCE_SECTION_NAMES)


def title_from_file_id(file_id: Optional[str], session_id: int) -> str:
    if not file_id:
        return f"Session {session_id}"
    stem = os.path.splitext(os.path.basename(file_id))[0]
    return stem.replace("_", " ").replace("-", " ").strip() or f"Session {session_id}"


def list_papers(limit: int = 100) -> List[Dict]:
    """Lists sessions that have a paper attached, newest first, with parsed-object counts."""
    rows = execute_query(
        """
        SELECT s.id AS session_id, s.file_id, s.status, s.created_at,
               COUNT(po.id) AS object_count
        FROM sessions s
        LEFT JOIN paper_objects po ON po.session_id = s.id
        WHERE s.file_id IS NOT NULL
        GROUP BY s.id, s.file_id, s.status, s.created_at
        ORDER BY s.id DESC
        LIMIT %s;
        """,
        (limit,),
        fetch=True,
    ) or []
    papers = []
    for r in rows:
        papers.append({
            "session_id": r["session_id"],
            "title": title_from_file_id(r.get("file_id"), r["session_id"]),
            "file_id": r.get("file_id"),
            "status": r.get("status"),
            "created_at": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else r.get("created_at"),
            "object_count": int(r.get("object_count") or 0),
            "parsed": int(r.get("object_count") or 0) > 0,
        })
    return papers


def load_paper(session_id: int, max_chars_per_section: int = 20000) -> Optional[PaperDocument]:
    """Loads one paper's text grouped by section. Returns None if the session has no parsed text."""
    session_rows = execute_query(
        "SELECT id, file_id FROM sessions WHERE id = %s;", (session_id,), fetch=True
    )
    if not session_rows:
        return None
    file_id = session_rows[0].get("file_id")

    objects = execute_query(
        """
        SELECT type, page, parent_id, text_content
        FROM paper_objects
        WHERE session_id = %s AND type IN ('paragraph', 'heading')
        ORDER BY page ASC, id ASC;
        """,
        (session_id,),
        fetch=True,
    ) or []
    if not objects:
        return None

    sections: Dict[str, str] = {}
    for obj in objects:
        text = (obj.get("text_content") or "").strip()
        if not text or obj.get("type") == "heading":
            continue
        name = (obj.get("parent_id") or "abstract").strip() or "abstract"
        current = sections.get(name, "")
        if len(current) < max_chars_per_section:
            sections[name] = (current + "\n" + text).strip()

    return PaperDocument(
        session_id=session_id,
        title=title_from_file_id(file_id, session_id),
        file_id=file_id,
        sections=sections,
    )


def load_papers(session_ids: List[int]) -> List[PaperDocument]:
    papers = []
    for sid in session_ids:
        doc = load_paper(sid)
        if doc is not None:
            papers.append(doc)
    return papers


def default_session_ids(limit: int = 25) -> List[int]:
    """Session ids of the most recent parsed papers."""
    return [p["session_id"] for p in list_papers(limit=limit) if p["parsed"]]

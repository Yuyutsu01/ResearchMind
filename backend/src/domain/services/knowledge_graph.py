"""
Cross-Paper Knowledge Graph builder.

Nodes:  one per paper, one per key concept.
Edges:  paper --mentions--> concept   (weight = occurrences in that paper)
        paper --related--> paper      (weight = Jaccard overlap of concept sets)

Concepts shared by two or more papers are always kept; each paper also keeps its
strongest own concepts so single-paper libraries still produce a useful graph.
"""

from typing import Dict, List, Optional

from src.domain.services.concept_extractor import extract_concepts, jaccard
from src.domain.services.paper_library import PaperDocument


def build_knowledge_graph(
    papers: List[PaperDocument],
    concepts_per_paper: int = 30,
    unique_concepts_kept: int = 8,
    max_nodes: int = 160,
) -> Dict:
    paper_concepts: Dict[int, Dict[str, Dict]] = {}
    for paper in papers:
        extracted = extract_concepts(paper.content_text, top_k=concepts_per_paper)
        paper_concepts[paper.session_id] = {c.key: c.to_dict() for c in extracted}

    # Which papers mention each concept
    concept_papers: Dict[str, List[int]] = {}
    for sid, concepts in paper_concepts.items():
        for key in concepts:
            concept_papers.setdefault(key, []).append(sid)

    shared_keys = {k for k, sids in concept_papers.items() if len(sids) >= 2}
    kept_keys = set(shared_keys)
    for sid, concepts in paper_concepts.items():
        own = [k for k in concepts if k not in shared_keys][:unique_concepts_kept]
        kept_keys.update(own)

    # Rank concepts so the node cap drops the weakest ones first
    def concept_strength(key: str) -> float:
        return len(concept_papers[key]) * 100 + sum(paper_concepts[s][key]["count"] for s in concept_papers[key])

    ranked = sorted(kept_keys, key=lambda k: (-concept_strength(k), k))
    ranked = ranked[: max(0, max_nodes - len(papers))]
    kept_keys = set(ranked)

    nodes: List[Dict] = []
    edges: List[Dict] = []

    for paper in papers:
        nodes.append({
            "id": f"paper:{paper.session_id}",
            "type": "paper",
            "label": paper.title,
            "session_id": paper.session_id,
            "concept_count": len(paper_concepts[paper.session_id]),
        })

    for key in ranked:
        sids = concept_papers[key]
        first = paper_concepts[sids[0]][key]
        total = sum(paper_concepts[s][key]["count"] for s in sids)
        nodes.append({
            "id": f"concept:{key}",
            "type": "concept",
            "label": first["label"],
            "kind": first["kind"],
            "weight": total,
            "paper_ids": sids,
            "shared": len(sids) >= 2,
        })
        for sid in sids:
            edges.append({
                "source": f"paper:{sid}",
                "target": f"concept:{key}",
                "type": "mentions",
                "weight": paper_concepts[sid][key]["count"],
            })

    similarities = paper_similarity(paper_concepts)
    for pair in similarities:
        if pair["score"] > 0:
            edges.append({
                "source": f"paper:{pair['a']}",
                "target": f"paper:{pair['b']}",
                "type": "related",
                "weight": pair["score"],
                "shared_concepts": pair["shared"],
            })

    shared_nodes = [n for n in nodes if n["type"] == "concept" and n["shared"]]
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "papers": len(papers),
            "concepts": len(ranked),
            "shared_concepts": len(shared_nodes),
            "edges": len(edges),
        },
        "shared_concepts": sorted(
            [{"label": n["label"], "paper_ids": n["paper_ids"], "weight": n["weight"]} for n in shared_nodes],
            key=lambda c: (-len(c["paper_ids"]), -c["weight"]),
        ),
        "similarity": similarities,
    }


def paper_similarity(paper_concepts: Dict[int, Dict[str, Dict]], max_shared_listed: int = 10) -> List[Dict]:
    ids = list(paper_concepts.keys())
    pairs = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a_keys, b_keys = set(paper_concepts[ids[i]]), set(paper_concepts[ids[j]])
            shared = sorted(a_keys & b_keys)
            pairs.append({
                "a": ids[i],
                "b": ids[j],
                "score": round(jaccard(a_keys, b_keys), 3),
                "shared": [paper_concepts[ids[i]][k]["label"] for k in shared[:max_shared_listed]],
            })
    pairs.sort(key=lambda p: -p["score"])
    return pairs


def build_graph_for_sessions(session_ids: Optional[List[int]] = None) -> Dict:
    """Loads papers from the library and builds their graph (most recent papers if no ids given)."""
    from src.domain.services.paper_library import default_session_ids, load_papers

    ids = session_ids or default_session_ids()
    papers = load_papers(ids)
    graph = build_knowledge_graph(papers)
    graph["session_ids"] = [p.session_id for p in papers]
    return graph

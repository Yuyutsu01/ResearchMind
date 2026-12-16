"""
Multi-Document Comparative Analysis.

Compares 2-5 parsed papers in two layers:
  1. Grounded layer (always available, no LLM): concept overlap, pairwise similarity,
     unique concepts per paper, and the text of matching sections (method, results...).
  2. Narrative layer (LLM via the AI Harness): a comparison matrix, agreements,
     disagreements and a recommendation. If the model is offline or returns an
     unexpected shape, a heuristic narrative built from layer 1 is used instead,
     and ``analysis_source`` says which one the caller got.
"""

import hashlib
import json
import re
from typing import Dict, List, Optional

from src.domain.services.concept_extractor import extract_concepts
from src.domain.services.knowledge_graph import paper_similarity
from src.domain.services.paper_library import PaperDocument

MIN_PAPERS = 2
MAX_PAPERS = 5

SECTION_ROLES: Dict[str, List[str]] = {
    "overview": ["abstract", "introduction", "overview", "summary"],
    "method": ["method", "approach", "model", "architecture", "framework", "algorithm", "proposed"],
    "results": ["result", "experiment", "evaluation", "benchmark", "empirical", "analysis"],
    "conclusion": ["conclusion", "discussion", "limitation", "future work"],
}

SYSTEM_PROMPT = """
You are a senior researcher writing a comparative analysis of several scientific papers for a colleague.
Use only the excerpts and concept lists provided. If something is not in the excerpts, say it is not reported.
Structure JSON as:
{
  "overview": "One paragraph on what these papers have in common and how they differ overall.",
  "comparison_matrix": [
    {"dimension": "Problem addressed", "entries": {"<paper title>": "short answer"}},
    {"dimension": "Method", "entries": {"<paper title>": "short answer"}},
    {"dimension": "Data / evaluation", "entries": {"<paper title>": "short answer"}},
    {"dimension": "Key result", "entries": {"<paper title>": "short answer"}},
    {"dimension": "Limitations", "entries": {"<paper title>": "short answer"}}
  ],
  "agreements": ["Point where the papers agree or build on each other"],
  "disagreements": ["Point where they conflict or make incompatible assumptions"],
  "recommendation": "Which paper to read or cite for what purpose."
}
"""


def _section_excerpts(paper: PaperDocument, chars: int = 900) -> Dict[str, str]:
    excerpts: Dict[str, str] = {}
    for role, keywords in SECTION_ROLES.items():
        for name, text in paper.sections.items():
            lowered = name.lower()
            if any(k in lowered for k in keywords):
                excerpts[role] = text[:chars]
                break
    if "overview" not in excerpts and paper.sections:
        excerpts["overview"] = next(iter(paper.sections.values()))[:chars]
    return excerpts


def _cache_key(session_ids: List[int], focus: Optional[str]) -> str:
    raw = f"{sorted(session_ids)}|{(focus or '').strip().lower()}"
    return f"cache:compare:{hashlib.sha256(raw.encode()).hexdigest()[:24]}"


def _valid_narrative(data: Dict) -> bool:
    return (
        isinstance(data, dict)
        and isinstance(data.get("overview"), str)
        and isinstance(data.get("comparison_matrix"), list)
        and all(isinstance(row, dict) and "dimension" in row for row in data["comparison_matrix"])
    )


def _heuristic_narrative(profiles: List[Dict], shared: List[str], similarity: List[Dict]) -> Dict:
    titles = [p["title"] for p in profiles]
    if similarity:
        best = similarity[0]
        by_id = {p["session_id"]: p["title"] for p in profiles}
        closest = f"The closest pair is “{by_id[best['a']]}” and “{by_id[best['b']]}” (concept overlap {best['score']:.0%})."
    else:
        closest = ""
    shared_text = ", ".join(shared[:8]) if shared else "no recurring concepts"
    overview = (
        f"Compared {len(profiles)} papers: {', '.join(titles)}. "
        f"They share {len(shared)} recurring concepts ({shared_text}). {closest}"
    ).strip()

    def first_sentence(text: Optional[str]) -> str:
        if not text:
            return "Not found in the parsed text."
        sentence = re.split(r"(?<=[.!?])\s+", text.strip())[0]
        return sentence[:280]

    matrix = []
    for role, label in [("overview", "Problem addressed"), ("method", "Method"),
                        ("results", "Key result"), ("conclusion", "Conclusion / limitations")]:
        matrix.append({
            "dimension": label,
            "entries": {p["title"]: first_sentence(p["excerpts"].get(role)) for p in profiles},
        })
    matrix.append({
        "dimension": "Distinctive concepts",
        "entries": {p["title"]: ", ".join(p["unique_concepts"][:6]) or "None stand out" for p in profiles},
    })

    return {
        "overview": overview,
        "comparison_matrix": matrix,
        "agreements": [f"Both/all papers work with “{c}”." for c in shared[:5]],
        "disagreements": [],
        "recommendation": "Connect an LLM provider (LLM_PROVIDER) for a written comparison; "
                          "this summary is built from concept overlap and section openings only.",
    }


def compare_papers(papers: List[PaperDocument], focus: Optional[str] = None, use_llm: bool = True) -> Dict:
    if len(papers) < MIN_PAPERS:
        raise ValueError(f"Comparative analysis needs at least {MIN_PAPERS} parsed papers.")
    if len(papers) > MAX_PAPERS:
        raise ValueError(f"Comparative analysis supports at most {MAX_PAPERS} papers at once.")

    concept_maps: Dict[int, Dict[str, Dict]] = {}
    profiles: List[Dict] = []
    for paper in papers:
        concepts = extract_concepts(paper.content_text, top_k=30)
        concept_maps[paper.session_id] = {c.key: c.to_dict() for c in concepts}
        profiles.append({
            "session_id": paper.session_id,
            "title": paper.title,
            "top_concepts": [c.label for c in concepts[:12]],
            "excerpts": _section_excerpts(paper),
        })

    key_sets = {sid: set(m) for sid, m in concept_maps.items()}
    shared_keys = set.intersection(*key_sets.values()) if key_sets else set()
    first_map = concept_maps[papers[0].session_id]
    shared_labels = [first_map[k]["label"] for k in sorted(shared_keys, key=lambda k: -first_map[k]["count"])]

    for profile in profiles:
        sid = profile["session_id"]
        others = set().union(*(key_sets[o] for o in key_sets if o != sid))
        unique = [concept_maps[sid][k]["label"] for k in concept_maps[sid] if k not in others]
        profile["unique_concepts"] = unique[:10]
        profile["sections_found"] = sorted(profile["excerpts"].keys())

    similarity = paper_similarity(concept_maps)

    narrative = None
    source = "heuristic"
    if use_llm:
        narrative = _llm_narrative(papers, profiles, shared_labels, focus)
        if narrative is not None:
            source = "llm"
    if narrative is None:
        narrative = _heuristic_narrative(profiles, shared_labels, similarity)

    return {
        "session_ids": [p.session_id for p in papers],
        "focus": focus,
        "papers": profiles,
        "shared_concepts": shared_labels,
        "similarity": similarity,
        "analysis": narrative,
        "analysis_source": source,
    }


def _llm_narrative(papers: List[PaperDocument], profiles: List[Dict], shared: List[str], focus: Optional[str]) -> Optional[Dict]:
    from src.runtime.harness.harness import ai_harness

    payload = {
        "focus": focus or "general comparison",
        "shared_concepts": shared[:15],
        "papers": [
            {
                "title": p["title"],
                "top_concepts": p["top_concepts"],
                "unique_concepts": p["unique_concepts"],
                "excerpts": p["excerpts"],
            }
            for p in profiles
        ],
    }
    user_prompt = "Compare these papers.\n" + json.dumps(payload, indent=2)
    try:
        result = ai_harness.execute(
            _cache_key([p.session_id for p in papers], focus),
            SYSTEM_PROMPT,
            user_prompt,
            session_id=0,
            max_token_budget=9000,
        )
    except Exception as e:
        print(f"[PaperComparison Warning] LLM narrative failed: {e}")
        return None
    return result if _valid_narrative(result) else None


def compare_sessions(session_ids: List[int], focus: Optional[str] = None) -> Dict:
    """Loads the papers for ``session_ids`` and compares them."""
    from src.domain.services.paper_library import load_papers

    unique_ids = list(dict.fromkeys(int(s) for s in session_ids))
    papers = load_papers(unique_ids)
    missing = [sid for sid in unique_ids if sid not in {p.session_id for p in papers}]
    result = compare_papers(papers, focus=focus)
    result["missing_session_ids"] = missing
    return result

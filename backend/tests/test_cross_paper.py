from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.domain.services.concept_extractor import extract_concepts, normalize
from src.domain.services.knowledge_graph import build_knowledge_graph
from src.domain.services.paper_comparison import compare_papers
from src.domain.services.paper_library import PaperDocument, load_paper
from src.domain.services import research_tools
from src.main import app

PAPER_A = PaperDocument(1, "Reward Shaping Study", "a.pdf", {
    "Abstract": "We study reward shaping in reinforcement learning. Potential-based reward shaping keeps "
                "the optimal policy. Reinforcement learning agents with reward shaping learn faster.",
    "3 Method": "Our method uses a potential function over states. The potential function is learned. "
                "We evaluate on Atari games with a deep Q network. The deep Q network is trained with PPO and PPO.",
    "5 Results": "Reward shaping improves sample efficiency by 30 percent on Atari games.",
})
PAPER_B = PaperDocument(2, "Curiosity Agents", "b.pdf", {
    "Abstract": "Intrinsic motivation drives exploration in reinforcement learning. Intrinsic motivation "
                "complements reward shaping. Reinforcement learning with intrinsic motivation explores more.",
    "Approach": "A forward dynamics model predicts the next state. The forward dynamics model error is the bonus. "
                "Experiments use Atari games, as reward shaping baselines do on Atari games.",
})
PAPER_C = PaperDocument(3, "Protein Folding", "c.pdf", {
    "Abstract": "Protein structure prediction with attention networks. Protein structure prediction is hard. "
                "Attention networks model residue pairs; attention networks scale well.",
})


def test_concept_extraction_finds_recurring_phrases_and_acronyms():
    concepts = extract_concepts(PAPER_A.full_text)
    keys = [c.key for c in concepts]
    assert normalize("reward shaping") in keys
    assert normalize("potential function") in keys
    assert "ppo" in keys
    # Stopword-led fragments are never concepts
    assert all(not k.startswith("the ") for k in keys)


def test_concept_extraction_empty_text():
    assert extract_concepts("") == []


def test_knowledge_graph_links_shared_concepts():
    graph = build_knowledge_graph([PAPER_A, PAPER_B, PAPER_C])
    node_ids = {n["id"] for n in graph["nodes"]}
    assert {"paper:1", "paper:2", "paper:3"} <= node_ids

    shared_labels = {c["label"].lower() for c in graph["shared_concepts"]}
    assert "reward shaping" in shared_labels
    assert "atari games" in shared_labels

    related = [e for e in graph["edges"] if e["type"] == "related"]
    pairs = {(e["source"], e["target"]) for e in related}
    assert ("paper:1", "paper:2") in pairs
    assert not any("paper:3" in p for p in pairs)  # protein paper shares nothing
    # Every edge points at an existing node
    for e in graph["edges"]:
        assert e["source"] in node_ids and e["target"] in node_ids
    assert graph["stats"]["papers"] == 3


def test_knowledge_graph_respects_node_cap():
    graph = build_knowledge_graph([PAPER_A, PAPER_B, PAPER_C], max_nodes=6)
    assert len(graph["nodes"]) <= 6


def test_comparison_heuristic_layer():
    result = compare_papers([PAPER_A, PAPER_B], use_llm=False)
    assert result["analysis_source"] == "heuristic"
    assert "Reinforcement learning" in result["shared_concepts"] or "reinforcement learning" in [
        s.lower() for s in result["shared_concepts"]]
    profile_a = result["papers"][0]
    assert "method" in profile_a["sections_found"] and "results" in profile_a["sections_found"]
    dims = [row["dimension"] for row in result["analysis"]["comparison_matrix"]]
    assert "Method" in dims
    assert set(result["analysis"]["comparison_matrix"][0]["entries"]) == {"Reward Shaping Study", "Curiosity Agents"}


def test_comparison_uses_valid_llm_narrative():
    narrative = {
        "overview": "Both study exploration.",
        "comparison_matrix": [{"dimension": "Method", "entries": {"A": "x", "B": "y"}}],
        "agreements": ["a"], "disagreements": ["b"], "recommendation": "Read A first.",
    }
    with patch("src.runtime.harness.harness.ai_harness.execute", return_value=narrative):
        result = compare_papers([PAPER_A, PAPER_B])
    assert result["analysis_source"] == "llm"
    assert result["analysis"]["recommendation"] == "Read A first."


def test_comparison_falls_back_on_malformed_llm_output():
    with patch("src.runtime.harness.harness.ai_harness.execute", return_value={"level_1": "junk"}):
        result = compare_papers([PAPER_A, PAPER_B])
    assert result["analysis_source"] == "heuristic"


def test_comparison_rejects_bad_paper_counts():
    with pytest.raises(ValueError):
        compare_papers([PAPER_A])
    with pytest.raises(ValueError):
        compare_papers([PAPER_A] * 6)


@patch("src.domain.services.paper_library.execute_query")
def test_load_paper_groups_paragraphs_by_section(mock_q):
    mock_q.side_effect = [
        [{"id": 5, "file_id": "attention_is_all_you_need.pdf"}],
        [
            {"type": "heading", "page": 1, "parent_id": "Intro", "text_content": "1 Intro"},
            {"type": "paragraph", "page": 1, "parent_id": "Intro", "text_content": "First."},
            {"type": "paragraph", "page": 1, "parent_id": "Intro", "text_content": "Second."},
            {"type": "paragraph", "page": 2, "parent_id": None, "text_content": "Orphan."},
        ],
    ]
    paper = load_paper(5)
    assert paper.title == "attention is all you need"
    assert paper.sections == {"Intro": "First.\nSecond.", "abstract": "Orphan."}


@patch("src.domain.services.paper_library.load_paper")
def test_read_section_matches_case_insensitively(mock_load):
    mock_load.return_value = PAPER_A
    assert research_tools.read_section(1, "method")["section"] == "3 Method"
    missing = research_tools.read_section(1, "appendix")
    assert "error" in missing and "Abstract" in missing["available_sections"]


client = TestClient(app)


@patch("src.domain.services.paper_library.load_papers", return_value=[PAPER_A, PAPER_B])
def test_compare_endpoint(_mock):
    res = client.post("/api/v1/compare", json={"session_ids": [1, 2], "focus": "exploration"})
    assert res.status_code == 200
    body = res.json()["comparison"]
    assert body["session_ids"] == [1, 2] and body["missing_session_ids"] == []


@patch("src.domain.services.paper_library.load_papers", return_value=[PAPER_A])
def test_compare_endpoint_needs_two_papers(_mock):
    res = client.post("/api/v1/compare", json={"session_ids": [1, 99]})
    assert res.status_code == 400


@patch("src.domain.services.paper_library.load_papers", return_value=[PAPER_A, PAPER_B])
def test_knowledge_graph_endpoint(_mock):
    res = client.get("/api/v1/knowledge-graph?session_ids=1,2")
    assert res.status_code == 200
    assert res.json()["graph"]["session_ids"] == [1, 2]
    assert client.get("/api/v1/knowledge-graph?session_ids=1,x").status_code == 400


def test_agents_endpoint():
    res = client.get("/api/v1/agents")
    assert res.status_code == 200
    names = [a["name"] for a in res.json()["agents"]]
    assert "explanation" in names and "math" in names

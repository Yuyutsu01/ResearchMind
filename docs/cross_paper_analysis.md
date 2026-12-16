# Cross-Paper Analysis: Knowledge Graph & Comparative Analysis

ResearchMind can now work across every paper in the library rather than one session at a time. Both features read papers through the [paper library](../backend/src/domain/services/paper_library.py). A paper is a session with an attached PDF whose paragraphs were stored in `paper_objects` by the ingestion worker. No new tables or migrations are needed.

In the UI, the **Library** button in the workspace header opens an overlay with two tabs: **Knowledge Graph** and **Compare Papers** ([ResearchLibrary.tsx](../frontend/src/components/library/ResearchLibrary.tsx)).

## Concept extraction

[concept_extractor.py](../backend/src/domain/services/concept_extractor.py) is deterministic (no LLM call), so the graph is instant, free and reproducible:

* **Phrases.** Bigrams and trigrams inside a sentence fragment that contain no stopword, appear at least twice, and are not all upper-case.
* **Acronyms.** Upper-case tokens of 2–8 characters (minus a stoplist such as `FIG`, `IEEE` or roman numerals), appearing at least twice.
* **Normalisation.** Keys are lower-cased and singularised, so "Language Models" and "language model" match across papers. The most common surface form is used as the label.
* **Ranking.** Count × length bonus (trigrams over bigrams; acronyms ×1.2). A bigram already contained in a kept trigram is dropped.
* Bibliography sections (`references`, `bibliography`, `works cited`) are excluded.

## Knowledge graph

[knowledge_graph.py](../backend/src/domain/services/knowledge_graph.py)

| Element | Meaning |
| :--- | :--- |
| `paper:<session_id>` node | one per paper |
| `concept:<key>` node | `weight` = total mentions, `paper_ids`, `shared` = in ≥ 2 papers |
| `mentions` edge | paper → concept, weight = mentions in that paper |
| `related` edge | paper ↔ paper, weight = Jaccard overlap of their concept sets (only when > 0) |

Shared concepts are always kept. Each paper also keeps its 8 strongest unshared concepts, so a one-paper library still gets a useful graph. The graph is capped at 160 nodes, and the weakest concepts are dropped first.

`GET /api/v1/knowledge-graph?session_ids=1,2,3` returns `{nodes, edges, stats, shared_concepts, similarity, session_ids}`. Without `session_ids` it uses the 25 most recent parsed papers.

The frontend view ([KnowledgeGraphView.tsx](../frontend/src/components/library/KnowledgeGraphView.tsx)) uses a small deterministic force layout drawn in SVG, with no new dependencies. Hover or click a node to highlight its neighbours. Shared concepts are amber, and the paper open in the workspace is blue.

## Comparative analysis

[paper_comparison.py](../backend/src/domain/services/paper_comparison.py) compares 2–5 papers in two layers:

1. **Grounded layer (always computed).** Shared concepts (present in every paper), unique concepts per paper, pairwise similarity, and excerpts of matching sections. Section names are mapped to roles by keyword: overview, method, results, conclusion.
2. **Narrative layer.** The excerpts and concept lists go through the AI Harness. The model returns an overview, a comparison matrix (problem, method, data/evaluation, key result, limitations), agreements, disagreements and a recommendation. The response is validated. If the provider is the offline mock, or the JSON has the wrong shape, a heuristic narrative built from layer 1 is used instead.

`analysis_source` (`"llm"` or `"heuristic"`) says which one was returned, and the UI shows it as a badge. Narratives are cached in Redis under a key derived from the sorted session ids and the focus text.

```http
POST /api/v1/compare
{"session_ids": [3, 7], "focus": "evaluation setup"}
```

The response is `{comparison: {session_ids, focus, papers, shared_concepts, similarity, analysis, analysis_source, missing_session_ids}}`. Fewer than 2 parsed papers, or more than 5, returns HTTP 400.

`GET /api/v1/papers` lists the library for the paper picker.

## Parser fix this depended on

Real uploads had **zero** rows in `paper_objects`. The equation detector in [pdf_parser.py](../backend/src/domain/parser/pdf_parser.py) used `\pi`, `\sigma` and similar inside a regex character class. Python rejects `\p` as a bad escape, so `parse_document_layout` raised on every PDF and ingestion never stored any objects. The detector is now a compiled `MATH_SYMBOL_RE` with literal Greek letters.

It also now needs a real math signal: `=`, `^`, `_`, `\`, a math operator or a Greek letter. Ordinary prose punctuation (`(`, `-`, `/`) no longer counts. Without this, two sample papers produced 653 and 367 "equations"; they now produce 43 and 35. Sessions created before this fix have no parsed objects. Re-upload those papers to include them.

Tests: [test_cross_paper.py](../backend/tests/test_cross_paper.py), [test_pdf_parser.py](../backend/tests/test_pdf_parser.py).

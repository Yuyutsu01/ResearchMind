# ResearchMind Features & Changes Log

This document tracks all features added, modified, or deleted within **ResearchMind**.

---

## [2026-12-16] - Cross-Paper Analysis, MCP Server & Plugin Agent Registry

### Added
* **Plugin Agent Registry** ([docs](plugin_agent_registry.md)):
  * `agent_registry.py` registers the 9 built-in agents and loads plugin agents from `backend/plugins/` or `RESEARCHMIND_AGENT_PLUGINS`.
  * `IntentRouter` adds plugin agents by selection type and follow-up keyword. `ResponseComposer` renders plugin output as generic Markdown sections.
  * `GET /api/v1/agents`. Example plugin: `backend/plugins/examples/limitations_agent.py`.
* **Cross-Paper Knowledge Graph** ([docs](cross_paper_analysis.md)):
  * Deterministic concept extraction (`concept_extractor.py`), graph builder (`knowledge_graph.py`), paper library reader (`paper_library.py`).
  * `GET /api/v1/papers` and `GET /api/v1/knowledge-graph`. SVG force-layout view in the new **Library** overlay.
* **Multi-Document Comparative Analysis** ([docs](cross_paper_analysis.md)):
  * `paper_comparison.py`: grounded concept-overlap layer plus a validated LLM narrative, with a heuristic fallback. `POST /api/v1/compare`.
  * "Compare Papers" tab in the Library overlay.
* **MCP Server** ([docs](mcp_integration.md)):
  * `src/adapters/mcp/server.py` (MCP SDK v2) exposes 8 tools from `research_tools.py` over stdio or streamable HTTP. `make mcp` / `make mcp-http`.
* **Tests**: `test_agent_registry.py`, `test_cross_paper.py`, `test_mcp_server.py`, `test_pdf_parser.py` (30 new tests).

### Fixed
* **PDF ingestion crashed on every PDF**: an invalid regex escape (`\pi`) in the equation detector raised `re.error`, so `paper_objects` stayed empty. The math detector now also ignores ordinary prose punctuation.
* **Text selections lost the explanation section**: `ParallelExecutor` called `ExplanationAgent.explain()` with an extra argument (`TypeError`).
* **Figure, citation and reference selections crashed the composer**: missing `level` argument.

### Changed
* `backend/Dockerfile` copies `plugins/`. `requirements.txt` adds `mcp>=2.3,<3`.

## [2026-07-21] - Comprehensive Reset & Rebuild (PaperOS Refactor)

### Added
* **Virtualized PDF Viewer Overlay**:
  * Implemented an `IntersectionObserver` in `ReadingWorkspace.tsx` to mount only visible pages (and immediate sibling buffers), preventing GPU canvas resource leaks.
  * Added floating selection menu allowing users to route highlighted text or layout objects directly to the Swarm.
* **Progressive Ingestion Worker**:
  * Created `background_worker.py` utilizing async priority queues to parse PDF outlines first, making documents readable in < 1.5 seconds, while Qdrant vector indexing and citation matching runs in the background.
* **Specialized Swarm Agents**:
  * Created `orchestrator.py` and `agents.py` containing math, background, visual, terminology, and citation expert modules.
* **L1 Redis Cache Integration**:
  * Connected `llm_adapter.py` queries to a local Redis cache to enable sub-50ms query retrievals on cached selection overlays.
* **PostgreSQL Schema Expansion**:
  * Created schemas for `paper_objects`, `object_relationships`, `research_notebook`, and `reading_timeline`.

### Deleted
* **Legacy Reinforcement Learning Strategist**:
  * Removed previous RL strategist components (`backend/src/domain/rl/strategist.py`) to align on the core Swarm AI paper assistant objective.
* **Legacy Blackboard Controllers**:
  * Cleared legacy blackboard agents to start fresh with a clean modular monolith directory structure.

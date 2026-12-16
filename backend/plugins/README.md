# ResearchMind Agent Plugins

Every `*.py` file in this folder (except files starting with `_`) is loaded at backend
startup and its `register(registry)` function is called. Plugins can add new swarm
agents without editing the orchestrator, intent router or response composer.

* Template: [`examples/limitations_agent.py`](examples/limitations_agent.py). Copy it here to enable it.
* Other locations: set `RESEARCHMIND_PLUGIN_DIR` to another folder, or list importable
  modules in `RESEARCHMIND_AGENT_PLUGINS` (comma-separated).
* Check what loaded: `GET /api/v1/agents` returns every agent plus any plugin load errors.

Full guide: [docs/plugin_agent_registry.md](../../docs/plugin_agent_registry.md).

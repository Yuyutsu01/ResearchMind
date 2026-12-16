# Plugin Agent Registry

The registry ([agent_registry.py](../backend/src/domain/swarm/agent_registry.py)) is the single source of truth for which swarm agents exist, how they are called and when they run. New agents can be added as plugins without touching the orchestrator, intent router or response composer.

## How it fits the pipeline

```
selection ─► IntentRouter ──► built-in route (ROUTE_MAP) + plugin agents for this selection type
                │
                ▼
         ParallelExecutor ──► agent_registry.run(name, AgentRequest)   (unknown name → "explanation")
                │
                ▼
         ResponseComposer ──► built-in tabs + one generic Markdown section per plugin agent
```

* **Built-in agents** (`explanation`, `math`, `background`, `visual`, `figure`, `table`, `citation`, `terminology`, `questions`) are registered at import time with `source="builtin"`. Their routing stays in `IntentRouter.ROUTE_MAP`.
* **Plugin agents** declare `selection_types` (use `"*"` for every selection) and `followup_keywords`. Follow-up questions check the built-in keywords first, then plugin keywords, then fall back to `explanation`.

## Writing a plugin

A plugin is a Python module with a `register(registry)` function:

```python
from src.runtime.harness.harness import ai_harness

def critique(request):          # request: AgentRequest(session_id, target_id, text, selection_type, reading_level)
    result = ai_harness.execute(cache_key, SYSTEM_PROMPT, request.text, session_id=request.session_id)
    result.setdefault("title", "Limitations & Assumptions")
    return result               # any JSON-serialisable dict

def register(registry):
    registry.register(
        "limitations", critique,
        description="Peer-review style critique.",
        selection_types=["text", "paragraph"],
        followup_keywords=["limitation", "weakness"],
    )
```

A complete template is [backend/plugins/examples/limitations_agent.py](../backend/plugins/examples/limitations_agent.py). Route LLM calls through `ai_harness.execute` so memory injection, token budgeting, cost tracking and Redis caching apply.

**Rendering.** If the result has a `markdown` key, the composer uses it verbatim under a `## <title>` heading. Otherwise every key is rendered as a labelled field, and lists and dicts become bullet lists.

## Loading

| Source | Setting | Default |
| :--- | :--- | :--- |
| Plugin folder | `RESEARCHMIND_PLUGIN_DIR` | `backend/plugins` (files starting with `_` are skipped; `examples/` is not scanned) |
| Importable modules | `RESEARCHMIND_AGENT_PLUGINS` | none (comma-separated, e.g. `mypkg.agents.glossary`) |

Plugins load once at API startup ([main.py](../backend/src/main.py)) and when the MCP server starts. A plugin that raises is skipped and recorded, so startup never fails because of a plugin. Registering an existing name raises an error unless `replace=True` is passed. Plugins can therefore only override a built-in agent on purpose.

The Docker image copies `backend/plugins/` to `/app/plugins`.

## Inspecting

`GET /api/v1/agents` (or the MCP `list_agents` tool) returns:

```json
{
  "agents": [{"name": "limitations", "source": "plugin:limitations_agent.py", "builtin": false,
              "selection_types": ["text", "paragraph"], "followup_keywords": ["limitation"], "description": "..."}],
  "load_errors": [{"source": ".../broken.py", "error": "RuntimeError: ..."}]
}
```

## Security note

Plugins are ordinary Python code that runs inside the backend process with its full permissions. Only put trusted code in the plugin folder. There is no API to upload or reload plugins.

## Fixes made alongside the registry

* `ParallelExecutor` passed a fourth `reading_level` argument to `ExplanationAgent.explain()`, which takes three. Every text and paragraph selection raised a `TypeError` and returned `{"error": ...}` for the explanation section. Dispatch now goes through the registry with the correct call.
* `ResponseComposer.compose()` called the background, visual and citation layouts without their required `level` argument. Figure, citation and reference selections crashed. `level` now defaults to `"Beginner"`.

Tests: [test_agent_registry.py](../backend/tests/test_agent_registry.py).

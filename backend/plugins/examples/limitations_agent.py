"""
Example ResearchMind plugin agent: Limitations Critic.

Copy this file into ``backend/plugins/`` (or point RESEARCHMIND_PLUGIN_DIR at a
folder that contains it) and restart the backend. The agent then:
  * runs alongside the built-in agents for text and paragraph selections, and
  * answers follow-up questions that mention "limitation", "weakness" or "assumption".

A plugin module only needs a ``register(registry)`` function. The handler gets an
``AgentRequest`` (session_id, target_id, text, selection_type, reading_level) and
returns a JSON-serialisable dict. Returning a "title" and "markdown" key controls
how the Response Composer renders the section; any other keys are rendered generically.
"""

from src.runtime.harness.harness import ai_harness

SYSTEM_PROMPT = """
You are a careful peer reviewer. For the selected passage, list the limitations,
hidden assumptions and threats to validity a critical reader should keep in mind.
Structure JSON as:
{
  "limitations": ["Limitation 1", "Limitation 2"],
  "hidden_assumptions": ["Assumption 1"],
  "what_would_strengthen_it": "One paragraph on evidence or experiments that would address these."
}
"""


def critique(request):
    cache_key = f"cache:agent:limitations:{request.session_id}:{request.target_id}:{hash(request.text) & 0xFFFFFFFF}"
    result = ai_harness.execute(
        cache_key,
        SYSTEM_PROMPT,
        f'Selected passage:\n"""{request.text}"""',
        session_id=request.session_id,
    )
    result = dict(result) if isinstance(result, dict) else {"limitations": [str(result)]}
    result.setdefault("title", "Limitations & Assumptions")
    return result


def register(registry):
    registry.register(
        "limitations",
        critique,
        description="Peer-review style critique: limitations, hidden assumptions, validity threats.",
        selection_types=["text", "paragraph"],
        followup_keywords=["limitation", "weakness", "assumption"],
    )

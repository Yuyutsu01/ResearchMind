import asyncio
import textwrap

import pytest

from src.domain.swarm.agent_registry import AgentRegistry, AgentRequest, agent_registry
from src.domain.swarm.intent_router import intent_router
from src.domain.swarm.response_composer import response_composer


def _req(text="hello"):
    return AgentRequest(session_id=1, target_id="t", text=text, selection_type="text")


def test_builtin_agents_registered():
    names = agent_registry.names()
    for expected in ["explanation", "math", "background", "visual", "figure", "table",
                     "citation", "terminology", "questions"]:
        assert expected in names
    assert all(spec["builtin"] for spec in agent_registry.list_specs() if spec["name"] == "math")


def test_register_run_and_duplicate_protection():
    reg = AgentRegistry()
    reg.register("echo", lambda r: {"echo": r.text}, selection_types=["table"])
    assert reg.run("echo", _req("abc")) == {"echo": "abc"}
    assert reg.plugin_agents_for_selection("TABLE") == ["echo"]
    assert reg.plugin_agents_for_selection("figure") == []
    with pytest.raises(ValueError):
        reg.register("echo", lambda r: {})
    reg.register("echo", lambda r: {"v": 2}, replace=True)
    assert reg.run("echo", _req()) == {"v": 2}


def test_unknown_agent_falls_back_to_explanation():
    reg = AgentRegistry()
    reg.register("explanation", lambda r: {"fallback": True}, source="builtin")
    assert reg.run("does-not-exist", _req()) == {"fallback": True}


def test_non_dict_results_are_wrapped():
    reg = AgentRegistry()
    reg.register("plain", lambda r: "text answer")
    assert reg.run("plain", _req()) == {"content": "text answer"}


def test_load_plugins_from_directory_and_record_errors(tmp_path):
    (tmp_path / "good_plugin.py").write_text(textwrap.dedent("""
        def register(registry):
            registry.register("glossary", lambda r: {"terms": [r.text]},
                              selection_types=["*"], followup_keywords=["glossary"])
    """))
    (tmp_path / "broken_plugin.py").write_text("raise RuntimeError('boom')\n")
    (tmp_path / "_private.py").write_text("raise RuntimeError('must be skipped')\n")

    reg = AgentRegistry()
    added = reg.load_plugins(plugin_dir=str(tmp_path), modules=[])
    assert added == ["glossary"]
    assert reg.get("glossary").source == "plugin:good_plugin.py"
    assert reg.plugin_agents_for_selection("equation") == ["glossary"]
    assert reg.plugin_agent_for_followup("Show me the GLOSSARY please") == "glossary"
    assert len(reg.load_errors) == 1 and "broken_plugin.py" in reg.load_errors[0]["source"]
    # Loading again does not double-register
    assert reg.load_plugins(plugin_dir=str(tmp_path), modules=[]) == []


def test_example_plugin_template_loads():
    import os
    from src.domain.swarm.agent_registry import DEFAULT_PLUGIN_DIR
    reg = AgentRegistry()
    added = reg.load_plugins(plugin_dir=os.path.join(DEFAULT_PLUGIN_DIR, "examples"), modules=[])
    assert added == ["limitations"]
    assert reg.load_errors == []


def test_intent_router_includes_plugin_agents():
    agent_registry.register("critic", lambda r: {"title": "Critic", "markdown": "Looks fine."},
                            selection_types=["paragraph"], followup_keywords=["critique"])
    try:
        agents = intent_router.route_intent("PARAGRAPH", "some text")
        assert agents[:3] == ["explanation", "background", "questions"]
        assert "critic" in agents
        assert "critic" not in intent_router.route_intent("equation", "x = y")
        assert intent_router.route_followup_intent("can you critique this?") == ["critic"]
        # Built-in keywords still win
        assert intent_router.route_followup_intent("critique the equation") == ["math"]
    finally:
        agent_registry.unregister("critic")


def test_parallel_executor_dispatches_text_selection_and_plugins():
    """Text selections route to the explanation agent; this used to raise a TypeError."""
    from src.domain.swarm.context_builder import SharedContext
    from src.domain.swarm.parallel_executor import parallel_executor

    agent_registry.register("critic", lambda r: {"title": "Critic", "markdown": f"Checked: {r.text}"})
    try:
        ctx = SharedContext(session_id=7, selection_text="Attention is all you need.", selection_type="text")
        results = asyncio.run(parallel_executor.execute_stream(7, ctx, ["explanation", "critic"]))
        assert "error" not in results["explanation"]
        assert results["critic"]["markdown"] == "Checked: Attention is all you need."

        composed = response_composer.compose("text", "Attention is all you need.", results)
        assert "## Critic" in composed["composed_markdown"]
        assert "Checked: Attention is all you need." in composed["composed_markdown"]
    finally:
        agent_registry.unregister("critic")


@pytest.mark.parametrize("selection_type", ["figure", "citation", "background"])
def test_composer_handles_every_selection_type(selection_type):
    """These branches used to raise TypeError (missing reading-level argument)."""
    out = response_composer.compose(selection_type, "sample", {})
    assert isinstance(out["composed_markdown"], str)

"""
Plugin Agent Registry for the ResearchMind Swarm.

A single place that knows which swarm agents exist, how to call them, and when
they should be activated. Built-in agents are registered at import time; extra
agents are loaded from plugin modules at startup.

Plugin sources (both optional):
  * RESEARCHMIND_PLUGIN_DIR      - directory scanned for ``*.py`` files
                                   (default: ``backend/plugins``; files starting
                                   with ``_`` are skipped).
  * RESEARCHMIND_AGENT_PLUGINS   - comma-separated importable module paths.

A plugin module exposes ``register(registry)`` and calls ``registry.register(...)``.
See ``backend/plugins/examples/limitations_agent.py`` for a working template.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

DEFAULT_PLUGIN_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "plugins")
)


@dataclass
class AgentRequest:
    """Everything an agent handler receives for one invocation."""
    session_id: int
    target_id: str
    text: str
    selection_type: str = "text"
    reading_level: str = "Beginner"


AgentHandler = Callable[[AgentRequest], Dict[str, Any]]


@dataclass
class AgentSpec:
    """Describes one swarm agent and when the IntentRouter should activate it."""
    name: str
    handler: AgentHandler
    description: str = ""
    # Selection types that activate this agent in addition to the built-in route.
    # Use "*" to activate for every selection. Built-in agents leave this empty
    # because IntentRouter.ROUTE_MAP already covers them.
    selection_types: Tuple[str, ...] = ()
    # Lower-case keywords that route a follow-up question to this agent.
    followup_keywords: Tuple[str, ...] = ()
    source: str = "builtin"

    @property
    def builtin(self) -> bool:
        return self.source == "builtin"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "selection_types": list(self.selection_types),
            "followup_keywords": list(self.followup_keywords),
            "source": self.source,
            "builtin": self.builtin,
        }


class AgentRegistry:
    """Registry of swarm agents, with plugin discovery."""

    def __init__(self):
        self._agents: Dict[str, AgentSpec] = {}
        self.load_errors: List[Dict[str, str]] = []
        self._loaded_sources: set = set()

    # ---- registration -------------------------------------------------
    def register(
        self,
        name: str,
        handler: AgentHandler,
        description: str = "",
        selection_types: Tuple[str, ...] | List[str] = (),
        followup_keywords: Tuple[str, ...] | List[str] = (),
        source: str = "plugin",
        replace: bool = False,
    ) -> AgentSpec:
        key = (name or "").strip().lower()
        if not key:
            raise ValueError("Agent name must be a non-empty string.")
        if not callable(handler):
            raise TypeError(f"Handler for agent '{key}' must be callable.")
        if key in self._agents and not replace:
            raise ValueError(f"Agent '{key}' is already registered (pass replace=True to override).")
        spec = AgentSpec(
            name=key,
            handler=handler,
            description=description,
            selection_types=tuple(s.strip().lower() for s in selection_types),
            followup_keywords=tuple(k.strip().lower() for k in followup_keywords),
            source=source,
        )
        self._agents[key] = spec
        return spec

    def unregister(self, name: str) -> bool:
        return self._agents.pop((name or "").lower(), None) is not None

    # ---- lookup -------------------------------------------------------
    def get(self, name: str) -> Optional[AgentSpec]:
        return self._agents.get((name or "").lower())

    def names(self) -> List[str]:
        return list(self._agents.keys())

    def list_specs(self) -> List[Dict[str, Any]]:
        return [spec.to_dict() for spec in self._agents.values()]

    def plugin_agents_for_selection(self, selection_type: str) -> List[str]:
        s_type = (selection_type or "text").lower().strip()
        return [
            spec.name
            for spec in self._agents.values()
            if not spec.builtin and ("*" in spec.selection_types or s_type in spec.selection_types)
        ]

    def plugin_agent_for_followup(self, question: str) -> Optional[str]:
        q = (question or "").lower()
        for spec in self._agents.values():
            if not spec.builtin and any(k and k in q for k in spec.followup_keywords):
                return spec.name
        return None

    # ---- execution ----------------------------------------------------
    def run(self, name: str, request: AgentRequest) -> Dict[str, Any]:
        """Runs an agent synchronously. Unknown names fall back to 'explanation'."""
        spec = self.get(name) or self.get("explanation")
        if spec is None:
            raise KeyError(f"No agent named '{name}' and no 'explanation' fallback registered.")
        result = spec.handler(request)
        if not isinstance(result, dict):
            result = {"content": result}
        return result

    # ---- plugin discovery --------------------------------------------
    def load_plugins(self, plugin_dir: Optional[str] = None, modules: Optional[List[str]] = None) -> List[str]:
        """
        Loads plugin modules and returns the names of agents they added.
        A failing plugin is recorded in ``load_errors`` and never stops startup.
        """
        before = set(self._agents)
        directory = plugin_dir if plugin_dir is not None else os.environ.get("RESEARCHMIND_PLUGIN_DIR", DEFAULT_PLUGIN_DIR)
        if modules is None:
            raw = os.environ.get("RESEARCHMIND_AGENT_PLUGINS", "")
            modules = [m.strip() for m in raw.split(",") if m.strip()]

        if directory and os.path.isdir(directory):
            for fname in sorted(os.listdir(directory)):
                if fname.endswith(".py") and not fname.startswith("_"):
                    self._load_file(os.path.join(directory, fname))

        for mod_path in modules:
            self._load_module(mod_path)

        added = [n for n in self._agents if n not in before]
        if added:
            print(f"[AgentRegistry] Loaded plugin agents: {added}")
        return added

    def _load_file(self, path: str):
        path = os.path.abspath(path)
        if path in self._loaded_sources:
            return
        mod_name = f"researchmind_plugin_{os.path.splitext(os.path.basename(path))[0]}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
            self._call_register(module, source=os.path.basename(path))
            self._loaded_sources.add(path)
        except Exception as e:
            self._record_error(path, e)

    def _load_module(self, mod_path: str):
        if mod_path in self._loaded_sources:
            return
        try:
            module = importlib.import_module(mod_path)
            self._call_register(module, source=mod_path)
            self._loaded_sources.add(mod_path)
        except Exception as e:
            self._record_error(mod_path, e)

    def _call_register(self, module, source: str):
        register_fn = getattr(module, "register", None)
        if not callable(register_fn):
            raise AttributeError("plugin module has no register(registry) function")
        register_fn(_SourceTaggedRegistry(self, source))

    def _record_error(self, source: str, err: Exception):
        msg = f"{type(err).__name__}: {err}"
        self.load_errors.append({"source": source, "error": msg})
        print(f"[AgentRegistry Warning] Plugin '{source}' failed to load: {msg}")


class _SourceTaggedRegistry:
    """Registry view handed to plugins, so each agent records which plugin added it."""

    def __init__(self, registry: AgentRegistry, source: str):
        self._registry = registry
        self._source = source

    def register(self, name: str, handler: AgentHandler, **kwargs) -> AgentSpec:
        kwargs["source"] = f"plugin:{self._source}"
        return self._registry.register(name, handler, **kwargs)

    def __getattr__(self, item):
        return getattr(self._registry, item)


def _register_builtins(registry: AgentRegistry):
    from src.domain.swarm.agents import (
        explanation_agent,
        math_agent,
        background_agent,
        visual_agent,
        figure_agent,
        table_agent,
        citation_agent,
        terminology_agent,
        question_agent,
    )

    builtins = [
        ("explanation", lambda r: explanation_agent.explain(r.session_id, r.target_id, r.text),
         "Detailed mentor-level explanation of a passage."),
        ("math", lambda r: math_agent.analyze_equation(r.session_id, r.target_id, r.text),
         "Equation breakdown, variables and derivation steps."),
        ("background", lambda r: background_agent.get_prerequisites(r.session_id, r.target_id, r.text),
         "Prerequisite concepts needed to understand the selection."),
        ("visual", lambda r: visual_agent.generate_diagram(r.session_id, r.target_id, r.text),
         "ASCII diagram and data-flow walkthrough."),
        ("figure", lambda r: figure_agent.explain_figure(r.session_id, r.target_id, r.text),
         "Figure interpretation: axes, trends, takeaways."),
        ("table", lambda r: table_agent.analyze_table(r.session_id, r.target_id, r.text),
         "Benchmark table analysis."),
        ("citation", lambda r: citation_agent.explain_citation(r.session_id, r.target_id, r.text),
         "Explains a cited work and why it is cited."),
        ("terminology", lambda r: terminology_agent.define_term(r.session_id, r.target_id, r.text),
         "Defines a technical term in paper context."),
        ("questions", lambda r: question_agent.predict_questions(r.session_id, r.target_id, r.text),
         "Predicts follow-up research questions."),
    ]
    for name, handler, desc in builtins:
        registry.register(name, handler, description=desc, source="builtin", replace=True)


agent_registry = AgentRegistry()
_register_builtins(agent_registry)

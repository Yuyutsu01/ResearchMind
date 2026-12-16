"""
Parallel Executor & Streaming Component for ResearchMind Swarm Architecture (Phase 3, 4, 5, 9)

Executes planned sub-agent tasks concurrently, streams section Markdown chunks 
progressively as soon as available, and uses single-pass consolidated reasoning 
to minimize total LLM requests.
"""

import asyncio
import time
from typing import Dict, Any, List, Callable, Optional
from src.domain.swarm.context_builder import SharedContext
from src.domain.swarm.agent_registry import agent_registry, AgentRequest

class ParallelExecutor:
    """
    Orchestrates parallel sub-agent execution with progressive section streaming.
    """

    async def execute_stream(
        self,
        session_id: int,
        context: SharedContext,
        agent_names: List[str],
        reading_level: str = "Beginner",
        on_section_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        Executes sub-agent tasks concurrently and emits completed section chunks to callback.
        """
        start_time = time.time()
        print(f"[ParallelExecutor] Executing parallel tasks for agents: {agent_names} (Level: {reading_level})")

        agent_results: Dict[str, Any] = {}
        names = []
        futures = []

        # Map agent names directly to execution coroutines
        for name in agent_names:
            names.append(name)
            futures.append(self._run_single_agent(name, session_id, context, reading_level, on_section_callback))

        # Run all planned agents concurrently
        results = await asyncio.gather(*futures, return_exceptions=True)

        for name, res in zip(names, results):
            if isinstance(res, Exception):
                print(f"[ParallelExecutor Warning] Agent '{name}' failed: {res}")
                agent_results[name] = {"error": str(res)}
            elif isinstance(res, dict):
                agent_results[name] = res

        elapsed = time.time() - start_time
        print(f"[ParallelExecutor] All parallel agents finished in {elapsed:.3f}s")
        return agent_results

    async def _run_single_agent(
        self,
        name: str,
        session_id: int,
        context: SharedContext,
        reading_level: str,
        callback: Optional[Callable[[str, Dict[str, Any]], None]]
    ) -> Dict[str, Any]:
        """
        Executes a single agent task in threadpool, then triggers streaming callback.
        """
        request = AgentRequest(
            session_id=session_id,
            target_id=context.target_id or "selection",
            text=context.selection_text,
            selection_type=getattr(context, "selection_type", "text") or "text",
            reading_level=reading_level,
        )

        def _call_agent():
            # Built-in and plugin agents are dispatched through the registry;
            # unknown names fall back to the explanation agent.
            return agent_registry.run(name, request)

        # Offload synchronous LLM call to async thread
        result = await asyncio.to_thread(_call_agent)

        # Stream progressive completion section callback
        if callback and callable(callback):
            try:
                callback(name, result)
            except Exception as e:
                print(f"[ParallelExecutor Warning] Callback failed for '{name}': {e}")

        return result

parallel_executor = ParallelExecutor()

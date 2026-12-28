"""Estacion barkeeper package: mission prompt + free-lane tool-using agent.

Public surface:
- ``load_mission_prompt()`` / ``prompt_path()`` — the mission system prompt.
- ``barkeeper_mode()`` — ``ESTACION_BARKEEPER=classic|agent`` (default classic).
- ``answer_query(query, router)`` — dispatch: classic barkeeper by default, the
  free-lane agent when ``ESTACION_BARKEEPER=agent``, classic fallback on error.
- ``run_agent(query, ...)`` — one agent run with explicit arguments.
"""
from estacion.barkeeper.agent import MAX_STEPS, answer_query, barkeeper_mode, free_lanes, run_agent
from estacion.barkeeper.prompt import clear_prompt_cache, load_mission_prompt, prompt_path

__all__ = [
    "MAX_STEPS",
    "answer_query",
    "barkeeper_mode",
    "clear_prompt_cache",
    "free_lanes",
    "load_mission_prompt",
    "prompt_path",
    "run_agent",
]

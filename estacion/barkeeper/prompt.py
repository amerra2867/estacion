"""Mission prompt loader for the Estacion barkeeper.

The mission lives in ``prompt.md`` next to this module so operators can read and
edit it as text. ``load_mission_prompt()`` returns it verbatim and caches it.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PROMPT_FILE = Path(__file__).resolve().parent / "prompt.md"


def prompt_path() -> Path:
    """Path of the mission prompt file (for docs, tests and operators)."""
    return PROMPT_FILE


@lru_cache(maxsize=1)
def load_mission_prompt() -> str:
    """Return the barkeeper mission system prompt verbatim (no truncation)."""
    return PROMPT_FILE.read_text(encoding="utf-8")


def clear_prompt_cache() -> None:
    """Drop the cached copy (tests / operators after editing prompt.md)."""
    load_mission_prompt.cache_clear()

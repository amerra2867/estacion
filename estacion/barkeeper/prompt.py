"""Mission prompt loader for the Estacion barkeeper.

The mission lives in ``prompt.md`` inside the package (``estacion/barkeeper/``)
so it ships in the wheel; ``prompt_path()`` resolves it through the package's
single asset root, ``estacion.paths.asset_path``. No absolute paths live here.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from estacion.paths import asset_path


def prompt_path() -> Path:
    """Path of the mission prompt file via the package asset root."""
    return asset_path("barkeeper", "prompt.md")


@lru_cache(maxsize=1)
def load_mission_prompt() -> str:
    """Return the barkeeper mission system prompt verbatim (no truncation)."""
    return prompt_path().read_text(encoding="utf-8")


def clear_prompt_cache() -> None:
    """Drop the cached copy (tests / operators after editing prompt.md)."""
    load_mission_prompt.cache_clear()

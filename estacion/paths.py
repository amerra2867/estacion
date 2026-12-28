"""Filesystem paths for estacion-port (isomux).

One resolution point so the bar can run as a registered isomux app (state
under ISOMUX_APP_DATA_DIR) or standalone (port/data). Resolved at import:
the app environment is set before the process starts.
"""
from __future__ import annotations

import os
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / "data"


def data_dir() -> Path:
    """The bar's persistent state directory."""
    override = os.environ.get("ISOMUX_APP_DATA_DIR") or os.environ.get("ESTACION_DATA_DIR")
    if override:
        return Path(override)
    return _DEFAULT


def bind_host() -> str:
    """Bind host: the office app registry's host when present, else loopback."""
    return os.environ.get("ISOMUX_APP_HOST") or "127.0.0.1"


def port_default() -> int:
    """PORT (app registry) > ESTACION_PORT > 8186."""
    raw = os.environ.get("PORT") or os.environ.get("ESTACION_PORT") or "8186"
    try:
        return int(raw)
    except ValueError:
        return 8186

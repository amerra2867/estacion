"""Filesystem paths for estacion (isomux port).

One resolution point so the bar can run as a registered isomux app (state
under ISOMUX_APP_DATA_DIR) or standalone. The standalone default is ./data
relative to the working directory — never the package parent, which for a pip
install would mean site-packages/data (audit F5). State directories are
created lazily by the writers that need them.
"""
from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    """The bar's persistent state directory.

    ISOMUX_APP_DATA_DIR > ESTACION_DATA_DIR > ./data (cwd-relative).
    """
    override = os.environ.get("ISOMUX_APP_DATA_DIR") or os.environ.get("ESTACION_DATA_DIR")
    if override:
        return Path(override)
    return Path.cwd() / "data"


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

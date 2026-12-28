"""#lobby relay — the office-lore bridge (R472203 descendant), file-drop only.

Upstream bridged the bar into the body's IRC channel (#body). The office
equivalent (LORE-MAPPING) is #lobby — the room chat. But an app process has no
office bearer, and no external comms may leave this box without Rowan's
explicit word. So the bridge is a LOCAL outbox:

  enabled (config)  -> bar events append lines to port/data/lobby-outbox.jsonl
  disabled (default)-> nothing is written, ever

A separate consumer script (scripts/lobby_relay_post.py) — run from an AGENT
turn, which holds the office bearer — drains the outbox and posts to the room
chat. The bar itself never sends anything anywhere.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from .paths import data_dir

logger = logging.getLogger(__name__)

_CONFIG_FILE = data_dir() / "lobby_relay.json"
_OUTBOX_FILE = data_dir() / "lobby-outbox.jsonl"

_DEFAULT_CONFIG = {
    "enabled": False,  # disabled by default; Rowan's explicit word enables it
    "max_notes_per_hour": 4,  # push-not-pull: notify, never spam
}


def load_config() -> dict:
    try:
        cfg = dict(_DEFAULT_CONFIG)
        if _CONFIG_FILE.exists():
            cfg.update(json.loads(_CONFIG_FILE.read_text()))
        return cfg
    except Exception:
        return dict(_DEFAULT_CONFIG)


def save_config(cfg: dict) -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps(cfg, indent=2))


def outbox_enabled() -> bool:
    return bool(load_config().get("enabled", False))


class _RateLimiter:
    _lock = threading.Lock()
    _recent: list[float] = []

    @classmethod
    def allow(cls, max_per_hour: int) -> bool:
        now = time.time()
        with cls._lock:
            cls._recent = [t for t in cls._recent if now - t < 3600]
            if len(cls._recent) >= max_per_hour:
                return False
            cls._recent.append(now)
            return True


def publish(event: str, detail: str) -> bool:
    """Append a bar event to the local outbox. Returns True if written.

    Disabled by default; rate-limited (push-not-pull); file-drop only —
    nothing leaves this box from this module.
    """
    cfg = load_config()
    if not cfg.get("enabled", False):
        return False
    if not _RateLimiter.allow(int(cfg.get("max_notes_per_hour", 4))):
        logger.debug("lobby relay rate-limited; event dropped: %s", event)
        return False
    try:
        data_dir().mkdir(parents=True, exist_ok=True)
        with _OUTBOX_FILE.open("a") as f:
            f.write(json.dumps({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "event": event,
                "detail": detail,
            }) + "\n")
        return True
    except Exception as exc:
        logger.warning("lobby outbox write failed (best-effort): %s", exc)
        return False


def drain() -> list[dict]:
    """Read and clear the outbox (consumer side, from an agent turn)."""
    try:
        if not _OUTBOX_FILE.exists():
            return []
        lines = _OUTBOX_FILE.read_text().splitlines()
        _OUTBOX_FILE.write_text("")
        return [json.loads(line) for line in lines if line.strip()]
    except Exception as exc:
        logger.warning("lobby outbox drain failed: %s", exc)
        return []


def peek() -> list[dict]:
    """Read the outbox WITHOUT clearing it."""
    try:
        if not _OUTBOX_FILE.exists():
            return []
        return [json.loads(line) for line in _OUTBOX_FILE.read_text().splitlines() if line.strip()]
    except Exception as exc:
        logger.warning("lobby outbox peek failed: %s", exc)
        return []

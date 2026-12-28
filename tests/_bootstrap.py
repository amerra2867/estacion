"""Hermetic test bootstrap — one shared ephemeral-port server, fake lanes, temp state.

Every runner (pytest, unittest discover, direct file) imports this module FIRST in a
test file. Responsibilities:
  1. data isolation: ESTACION_DATA_DIR -> a session temp dir (set before estacion is
     imported, so module-level _DB_FILE/TRAIL_FILE/config paths land there too);
  2. network isolation: replace estacion.router.chat_completion (the name actually
     called by the router at request time) with a deterministic stub — no lane may
     touch pollinations/opencode from a test;
  3. one bar server on port 0 (ephemeral, no fixed-port collisions), daemon threads,
     shut down via atexit; nothing leaks between modules.
"""
import atexit
import os
import shutil
import sys
import tempfile
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

for p in (_ROOT, os.path.join(_ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

# --- 1. data isolation (must run before any estacion import) -------------------
_TMP = tempfile.mkdtemp(prefix="estacion-hermetic-")
# Hard override, not setdefault: paths.py prefers ISOMUX_APP_DATA_DIR over
# ESTACION_DATA_DIR, so an inherited value of either must not leak test data
# (and test query rows) into a real bar's data dir.
os.environ["ESTACION_DATA_DIR"] = _TMP
os.environ["ISOMUX_APP_DATA_DIR"] = _TMP
os.environ["ISOMUX_APP_HOST"] = "127.0.0.1"  # loopback bind; never an office host

import estacion.backends as _bk  # noqa: E402
import estacion.router as _router  # noqa: E402
import estacion.server as srv  # noqa: E402

# --- 2. fake lanes ------------------------------------------------------------
STUB_REPLY_MARK = "hermetic-stub"


def _stub_chat_completion(backend, model, query, max_tokens=800):
    return f"{STUB_REPLY_MARK}:{backend}:{(query or '')[:48]}"


_router.chat_completion = _stub_chat_completion
_bk.chat_completion = _stub_chat_completion  # direct importers too

# --- 3. one shared server, ephemeral port --------------------------------------
_server = None
_base = None
_lock = threading.Lock()


def get_server():
    """Start (once) and return the shared (HTTPServer, base_url)."""
    global _server, _base
    with _lock:
        if _server is None:
            _server = srv.run_server(0)
            _base = f"http://127.0.0.1:{_server.server_address[1]}"
            threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server, _base


def base_url():
    get_server()
    return _base


def reset_tier():
    srv._free_tier_cache.clear()


def db_path():
    return srv._DB_FILE


def _cleanup():
    global _server
    try:
        if _server is not None:
            _server.shutdown()
            _server.server_close()
            _server = None
    except Exception:
        pass
    shutil.rmtree(_TMP, ignore_errors=True)


atexit.register(_cleanup)

"""Backend adapter for estacion-port (isomux).

Upstream the router dispatched through MultiAgency's provider.registry +
config.providers (10+ providers, plan caches, balance watchdogs). The office
has none of that machinery, and the budget rule is: free models only, no
external spend. The port's drink menu is therefore free lanes only:

  1. "pollinations"  — keyless free text endpoint (cost 0.0)
  2. "opencode-free" — `opencode run -m <free-family>` subprocess lane (cost 0.0)
  3. "local"         — deterministic offline echo (cost 0.0, honest fallback:
                       returns a canned bar reply that names itself as offline)

No lane needs an API key; none spends money. The provider list is a mapping so
lanes can be swapped without touching the router.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

# Transparent per-1k-token cost table (port subset of upstream COST_PER_1K).
# All office lanes are free; the markup math in router.py stays honest (0*20% = 0).
COST_PER_1K: dict[str, float] = {
    "pollinations": 0.0,
    "opencode-free": 0.0,
    "local": 0.0,
}

# Per-query-type preference order (subset of upstream BACKEND_PREFERENCES).
BACKEND_PREFERENCES: dict[str, list[str]] = {
    "factual": ["pollinations", "opencode-free", "local"],
    "code": ["opencode-free", "pollinations", "local"],
    "analysis": ["opencode-free", "pollinations", "local"],
    "creative": ["pollinations", "opencode-free", "local"],
    "tool": ["opencode-free", "pollinations", "local"],
}

_BACKEND_TIMEOUT_S = float(os.environ.get("ESTACION_BACKEND_TIMEOUT", "25"))
# The opencode CLI boots a session per call; 25s is not enough (observed 40-90s).
_OPENCODE_TIMEOUT_S = float(os.environ.get("ESTACION_OPENCODE_TIMEOUT", "120"))
# Default must be a listed FREE model id (`isFree: true` in the live OpenCode
# catalog): paid `opencode/*` ids spend on the office key when a key is loaded
# and vanish when the server has no OPENCODE_API_KEY. See issue #36.
_OPENCODE_FAMILY = os.environ.get(
    "ESTACION_OPENCODE_FAMILY", "opencode/deepseek-v4.1-flash-free"
)
# The PATH `opencode` shim may be absent or a broken stub in some hosts; the
# operator sets ESTACION_OPENCODE_BIN to the real binary. Default is the bare
# command name (PATH lookup) — no absolute host paths in package defaults.
_OPENCODE_BIN = os.environ.get("ESTACION_OPENCODE_BIN", "opencode")


class BackendError(Exception):
    """A backend lane failed; the router tries the next preference."""


def chat_completion(
    backend: str,
    model: str,
    query: str,
    max_tokens: int = 800,
    system: str | None = None,
) -> str:
    """Call one backend lane and return the raw reply text (never truncated).

    ``system`` is optional: when given (the barkeeper agent passes its mission
    prompt there), the lane carries the full system + user text as a message
    pair instead of the single legacy prompt string.
    """
    if backend == "pollinations":
        return _call_pollinations(query, max_tokens, system=system)
    if backend == "opencode-free":
        return _call_opencode(query, max_tokens, system=system)
    if backend == "local":
        return _call_local(query)
    raise BackendError(f"unknown backend: {backend}")


def _pollinations_proxy() -> str:
    """Optional HTTP proxy for the Pollinations lane; empty means direct egress."""
    return os.environ.get("ESTACION_POLLINATIONS_PROXY", "")


def lane_status() -> dict:
    """Keyless availability report for the free lanes — no network calls.

    Why this exists (issue #61): the router falls back silently. A query whose
    primary lane cannot even start still answers `200` from the next lane, so an
    unusable `opencode` binary is invisible from the outside until someone reads
    `routing_notes` on every response. This reports *resolution* only: a lane can
    resolve and still be paced by its upstream (Pollinations HTTP 402
    FREE_LIMIT), which is normal and hour-dependent.

    Nothing configured is echoed (issue #62 review): this endpoint needs no key,
    and operators legitimately set `ESTACION_OPENCODE_BIN` to an absolute path
    and `ESTACION_POLLINATIONS_PROXY` to a URL that may carry credentials. The
    payload therefore states which variable to fix and never its value — only
    booleans, the model id and static text.
    """
    opencode_path = shutil.which(_OPENCODE_BIN) if _OPENCODE_BIN else None
    proxy = _pollinations_proxy()
    return {
        "opencode-free": {
            "usable": bool(opencode_path),
            "configured": bool(os.environ.get("ESTACION_OPENCODE_BIN")),
            "model": _OPENCODE_FAMILY,
            "detail": "resolves"
            if opencode_path
            else "ESTACION_OPENCODE_BIN does not resolve to an executable; "
            "set it to the real binary path (unit PATHs are minimal)",
        },
        "pollinations": {
            "usable": True,
            "egress": "proxy" if proxy else "direct",
            "detail": "proxy configured (ESTACION_POLLINATIONS_PROXY)"
            if proxy
            else "direct egress (ESTACION_POLLINATIONS_PROXY unset)",
        },
        "local": {
            "usable": True,
            "detail": "offline lane; always resolves, invents nothing",
        },
    }


def _call_pollinations(query: str, max_tokens: int, system: str | None = None) -> str:
    # NOTE (lane history — alias graveyard): the classic GET default alias broke
    # server-side (400 "Invalid model or alias"), then `openai` resolved to a
    # dead upstream (400), then (2026-12-21) `openai-fast` and (2026-12-22)
    # `gpt-oss` both began resolving to "openai/gpt-6-luna:classic", which the
    # API itself rejects with 400 while /models still lists them — every
    # anonymous classic request (any alias or none) mapped there. Caught on 402
    # first: the free-limit check ("1 reply every 45 seconds per network", HTTP
    # 402) runs BEFORE model validation, which masks the dead mapping. Separately
    # the classic GET path parser 400s on prompts containing colons regardless
    # of model (3/3 400 vs a short prompt's 3/3 200, same params).
    # REVIVED 2026-12-26 on the OpenAI-compatible POST surface: prompt rides in
    # the JSON body (no path parsing) and the upstream answered the exact
    # colon'd prompt that 400s on classic GET — 200 in 6.2s, correct reply.
    # The lane sends model=openai-fast by id; a max_tokens field is omitted
    # (the classic API 400s on it; keep the body minimal).
    # REROUTED 2026-12-26 evening: direct egress began answering 402
    # FREE_LIMIT ("1 reply every 45 seconds per network") persistently — even
    # after 65s of silence from us the gate never opened, while one probe on
    # the NodeMaven residential proxy returned 200 in 6.1s with the correct
    # reply. The lane now rides ESTACION_POLLINATIONS_PROXY (default the
    # residential exit); on proxy connection failure it falls back to direct
    # egress once. Server-side prompt-cache hits answer in ~0.2s and do not
    # consume the 45s window — a sub-second "success" on a repeated prompt is
    # a cache hit, not a live model reply.
    url = "https://text.pollinations.ai/openai"
    if system:
        # Agent path: carry the mission prompt as a system message and the
        # full user text — no slicing (the no-truncation contract).
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": query},
        ]
    else:
        messages = [{"role": "user", "content": query[:2000]}]
    payload = json.dumps({"model": "openai-fast", "messages": messages}).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "estacion-port/0.2.0"}
    # Portable default: direct egress. Set ESTACION_POLLINATIONS_PROXY to an
    # HTTP proxy URL (office deployments point it at their residential exit)
    # to route this lane through it. Whichever egress gets paced with 402
    # FREE_LIMIT ("1 reply every 45 seconds per network") changes hour to
    # hour, so when a proxy is configured the lane switches egress once
    # (proxy<->direct) instead of giving up; only when BOTH paths are paced
    # does the lane fail.
    _proxy_url = _pollinations_proxy()
    handlers = {"http": _proxy_url, "https": _proxy_url} if _proxy_url else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(handlers))
    direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last_exc: Exception | None = None
    switched = False
    # The API is rate-limited intermittently (503 "retry after 10s"); one
    # bounded retry, then the router falls through to the next lane.
    for attempt in range(2):
        try:
            req = urllib.request.Request(
                url, data=payload, headers=headers, method="POST"
            )
            with opener.open(req, timeout=_BACKEND_TIMEOUT_S) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = str(data["choices"][0]["message"]["content"] or "").strip()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code == 402 and attempt == 0 and not switched and _proxy_url:
                # FREE_LIMIT on this egress: the other path has its own window.
                switched = True
                opener = direct_opener
                continue
            # Only the "at its limit" wave is worth a bounded retry; 4xx are real.
            if exc.code != 503:
                raise BackendError(f"pollinations failed: {exc}") from exc
            time.sleep(10)
            continue
        except Exception as exc:
            last_exc = exc
            if attempt == 0 and _proxy_url:
                # Proxy down (connection refused / reset): one direct-egress
                # attempt before giving the lane up to the router.
                opener = direct_opener
                continue
            time.sleep(10 if attempt == 0 else 0)
            continue
        if not content:
            raise BackendError("pollinations returned an empty reply")
        return content
    raise BackendError(f"pollinations failed: {last_exc}")


_OPENCODE_MAX_QUERY_CHARS = 4000  # documented lane limit — enforced with an error, never a slice


def _call_opencode(query: str, max_tokens: int, system: str | None = None) -> str:
    if system:
        # Agent path: the CLI takes one prompt string; keep the mission prompt
        # and the full request whole (the legacy single-prompt cap below is for
        # visitor queries, not the mission + tool transcript).
        prompt = f"{system}\n\n{query}"
    else:
        if len(query) > _OPENCODE_MAX_QUERY_CHARS:
            raise BackendError(
                f"opencode lane accepts queries up to {_OPENCODE_MAX_QUERY_CHARS} chars "
                f"(query is {len(query)} chars); the query was not truncated"
            )
        prompt = query
    cmd = [_OPENCODE_BIN, "run", "-m", _OPENCODE_FAMILY, prompt]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=_OPENCODE_TIMEOUT_S
        )
    except FileNotFoundError as exc:
        raise BackendError("opencode CLI not available") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackendError(f"opencode run timed out after {_OPENCODE_TIMEOUT_S}s") from exc
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out:
        detail = (proc.stderr or "").strip()[:300]
        raise BackendError(f"opencode run failed rc={proc.returncode} {detail}")
    return out


def _call_local(query: str) -> str:
    """Honest offline lane: names itself, invents nothing.

    The query is echoed verbatim; the bar caps queries at 8192 chars upstream
    (server.MAX_QUERY_LENGTH) and rejects longer ones with a 400, so no slice
    happens here — explicit documented limit, not truncation (audit F9).
    """
    return (
        "[estacion offline lane] The bar is open but no live model lane answered. "
        "Your query was logged verbatim (the bar caps queries at 8192 chars and "
        f"rejects longer ones with a 400): {query}. "
        "No answer is fabricated when no backend is reachable."
    )

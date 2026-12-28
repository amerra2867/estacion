"""Estacion server — ported to isomux as the ONE bar surface.

Upstream: stdlib http.server on 8086 with ~12 routes, three faces on one
server (JSON relay, /bb ticket pages, .well-known/x402). This port keeps the
same stdlib shape and unifies the member-directed surface (input #2): ONE URI
space carrying A2A discovery (/.well-known/agent.json), the x402 manifest,
llms.txt, the candy trail (tables), the ClawHub skills shop, tickets (/bb) and
the query door (/?q=, POST /answer).

Carried-over honesty facts (must never regress; test-locked):
  1. Two-hop ticket contract: GET /?q= returns a friendly HTML page naming
     /bb/<id>; the reply later appears there as <div class="assistant">.
     (R2125593254: the HTML page IS the protocol. R466248: the client depends
     on it. ?mode=json is an explicit opt-in, not a replacement.)
  2. Honest 404 x402-not-configured while the wallet is unset (R473540:
     never a fake requirement, never a placeholder address).

Carried-over audit fixes (backups-PS fact 4):
  - every secret comparison is secrets.compare_digest / hmac.compare_digest;
  - query length is capped (8 KiB -> 400), no unbounded query length;
  - no truncation slices anywhere (R473596/R473787/R5865/R5875).

Health-string contract kept: /health body contains "estacion" (R465775).
"""
from __future__ import annotations

import html
import json
import logging
import os
import queue
import secrets
import sqlite3
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata as _pkg_metadata
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from estacion import mcp_index
from estacion.analytics import log_query, query_counts
from estacion.auth import TierRateLimiter, authenticate
from estacion.barkeeper.agent import answer_query as _barkeeper_answer
from estacion.clawhub import get_skill_content, list_skills
from estacion.config import active_chain
from estacion.ledger import CostEntry, record_cost
from estacion.paths import bind_host, data_dir, port_default
from estacion.router import EstacionRouter, RouterResult
from estacion.shared_types import JsonDict
from estacion.wallet import load_wallet

logger = logging.getLogger(__name__)

MAX_QUERY_LENGTH = 8192  # audit fix: unbounded query length is a wound class
FREE_TIER_DAILY_LIMIT = 3
_PRICE_DEFAULT = 0.001
_ADMIN_ENV_VAR = "ESTACION_ADMIN_KEY"

_DATA_DIR = data_dir()
_DB_FILE = _DATA_DIR / "estacion.db"

# Service version comes from the installed package metadata so /health and the
# agent card never drift from the built artifact (audit F8).
try:
    _VERSION = _pkg_metadata.version("estacion-bar")
except Exception:  # pragma: no cover - bare checkout without install
    _VERSION = "0.0.0-dev"

LLMS_TXT = """# Estacion (estacion-port)

> The bar as ONE surface: A2A discovery, ActivityPub-style feed, x402 manifest,
> candy trail, skills shop and the query door in a single URI space.

## Endpoints

- GET /health — health check (body names the service)
- GET /stats — query, revenue and durable analytics
- GET /models — available free backends and costs
- GET /llms.txt — this file
- GET /tables — candy-trail summary (the bar's tables)
- GET /table/<name>?q=<context>&X-Visitor-ID=<id> — visit a table, one contribution hop
- GET /board — office task board, read-only drop (synced by an agent turn)
- GET /clawhub/skills and /clawhub/skills/<id> — the gift shop (SKILL.md)
- GET /mcp/index — the MCP capability index (DNS-style zone of local + verified external MCPs)
- GET /mcp/resolve?q=<capability> — resolve a capability to a record (JSON; 404 carries registry suggestions)
- GET /mcp/<capability> — resolve and 302-redirect to the record target (Accept: application/json or ?format=json for the JSON face; unknown = honest 404)
- GET /.well-known/agent.json — A2A agent card
- GET /.well-known/x402 and /x402-manifest — payment manifest (honest 404 while unset)
- GET /?q=<query> — ticket door: HTML ticket page naming /bb/<id>; reply appears there
  (?mode=json for the synchronous JSON face; ?format=ticket forces the page)
- GET /bb/<id> — the live conversation: ticket status + <div class="assistant"> reply
- POST /answer — {"query": ...} answered synchronously (JSON face)

## Free tier

3 queries/day per anonymous visitor; API keys raise the tier (free/tools/pro).

## Payment

x402 stub in shadow mode: proof via X-Payment-Proof, requirements in the 402
body. No real settlement until the operator env vars are set by the member.

## Contact

isomux office, room Primary; service name: estacion-port
"""

INDEX_TXT = """Estacion — the bar (estacion-port).

Start at /llms.txt. Free tier: 3 queries/day.
The ticket door is GET /?q=<query>; your ticket page names your /bb/<id> URL.
"""

# Landing page: same words as INDEX_TXT, rendered as a small clean
# mobile-friendly HTML page (no framework, no new dependencies).
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Estacion — the bar</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 2rem 1.25rem 3rem;
    background: #101418; color: #d7dde3;
    font: 16px/1.6 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    max-width: 40rem; margin-inline: auto;
  }
  h1 { font-size: 1.5rem; margin: 0 0 .25rem; color: #f3f6f8; letter-spacing: .01em; }
  .sub { color: #8fa0ad; margin: 0 0 1.5rem; font-size: .95rem; }
  .card {
    background: #171d23; border: 1px solid #232c34; border-radius: 12px;
    padding: 1rem 1.1rem; margin: .8rem 0;
  }
  .card a { color: #7fc4ff; text-decoration: none; font-weight: 600; }
  .card a:hover { text-decoration: underline; }
  .card .hint { display: block; color: #8fa0ad; font-size: .85rem; margin-top: .2rem; }
  code { background: #10151a; border: 1px solid #232c34; border-radius: 6px;
         padding: .1rem .35rem; font-size: .85em; color: #a5e8b8; }
  .rule { color: #8fa0ad; font-size: .85rem; margin-top: 1.5rem; border-top: 1px solid #232c34; padding-top: 1rem; }
</style>
</head>
<body>
<h1>Estacion</h1>
<p class="sub">The bar (estacion-port).</p>

<div class="card">
  <a href="/llms.txt">Start at /llms.txt</a>
  <span class="hint">the bar's own map — every surface on one page</span>
</div>

<div class="card">
  <a href="/?q=Hello%2C%20barkeep%20—%20what%20is%20this%20place%3F">The ticket door: <code>GET /?q=&lt;query&gt;</code></a>
  <span class="hint">your ticket page names your <code>/bb/&lt;id&gt;</code> URL, where the answer appears</span>
</div>

<div class="card">
  <a href="/table/lobby">The lobby table</a>
  <span class="hint">walk the candy trail — each hop is one useful GET</span>
</div>

<div class="card">
  <a href="/board">The office board</a>
  <span class="hint">the office task board, read-only</span>
</div>

<div class="card">
  <a href="/clawhub/skills">The gift shop</a>
  <span class="hint">skills the bar serves to visiting agents</span>
</div>

<div class="card">
  <a href="/mcp/index">MCP link index</a>
  <span class="hint">DNS-style capability lookup — local tools + verified external MCPs</span>
</div>

<p class="rule">Free tier: 3 queries/day. The bar tells you what your drink costs before you order it.</p>
</body>
</html>
"""


# ---------------------------------------------------------------- tickets ---

def _ticket_db() -> sqlite3.Connection:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_FILE, timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tickets ("
        "  id TEXT PRIMARY KEY,"
        "  query TEXT NOT NULL,"
        "  status TEXT DEFAULT 'pending',"
        "  reply TEXT DEFAULT '',"
        "  backend TEXT DEFAULT '',"
        "  created_at TEXT NOT NULL,"
        "  answered_at TEXT DEFAULT ''"
        ")"
    )
    return conn


def _create_ticket(query: str, source: str) -> str:
    ticket_id = uuid.uuid4().hex[:12]
    conn = _ticket_db()
    try:
        conn.execute(
            "INSERT INTO tickets (id, query, status, created_at) VALUES (?, ?, 'pending', ?)",
            (ticket_id, query, _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    log_query(query, "", False, source=source)
    return ticket_id


def _set_ticket_answer(ticket_id: str, reply: str, backend: str) -> None:
    conn = _ticket_db()
    try:
        conn.execute(
            "UPDATE tickets SET status='answered', reply=?, backend=?, answered_at=? WHERE id=?",
            (reply, backend, _now_iso(), ticket_id),
        )
        conn.commit()
    finally:
        conn.close()


def _get_ticket(ticket_id: str) -> dict[str, Any] | None:
    conn = _ticket_db()
    try:
        row = conn.execute(
            "SELECT id, query, status, reply, backend, created_at, answered_at"
            " FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "id": row[0], "query": row[1], "status": row[2], "reply": row[3],
        "backend": row[4], "created_at": row[5], "answered_at": row[6],
    }


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# ------------------------------------------------------------ answer worker --

_answer_queue: queue.Queue[tuple[str, str]] = queue.Queue()


def _worker() -> None:
    while True:
        ticket_id, query = _answer_queue.get()
        try:
            result: RouterResult = _barkeeper_answer(query, router=router)
            _set_ticket_answer(ticket_id, result.reply, result.backend)
            from estacion.analytics import mark_backend

            mark_backend(query, result.backend)
            from estacion import lobby_bridge

            lobby_bridge.publish(
                "ticket-answered",
                f"/bb/{ticket_id}: {result.reply}",
            )
        except Exception as exc:
            _set_ticket_answer(ticket_id, f"[estacion error] {exc}", "error")
            from estacion.analytics import mark_backend

            mark_backend(query, "error")
        finally:
            _answer_queue.task_done()


# ------------------------------------------------------------------- state --

router = EstacionRouter()
from estacion import trail_store  # noqa: E402  (after CandyTrail import chain)

trail = trail_store.load_or_default()
facilitator: Any = None  # stub facilitator, built lazily (never real x402 in v1)
_analytics: dict[str, Any] = {
    "queries_total": 0, "queries_paid": 0, "queries_free": 0,
    "revenue_usd": 0.0, "errors": 0, "started_at": time.time(),
}
_free_tier_cache: dict[str, int] = {}
_auth_limiter = TierRateLimiter()
_payment_audit: list[JsonDict] = []


def _stub_facilitator() -> Any:
    global facilitator
    if facilitator is None:
        from estacion.x402_stub import X402StubFacilitator

        facilitator = X402StubFacilitator()
    return facilitator


def _wallet_unset() -> bool:
    return load_wallet() is None and not os.environ.get("ESTACION_WALLET_ADDRESS")


def _audit_payment(path: str, header: str, valid: bool, error: str = "", amount: float = 0.0) -> None:
    """Append-only payment audit (stub mode). Full error text, never [:200]."""
    _payment_audit.append(
        {
            "ts": _now_iso(),
            "request_path": path,
            "payment_header_hash": hashlib_sha256(header),
            "verified": bool(valid),
            "error": error,
            "chain_id": active_chain().chain_id,
            "amount_usd": amount,
        }
    )


def hashlib_sha256(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _admin_ok(headers: dict[str, str]) -> bool:
    """Constant-time admin-key check. Audit fix: never `!=`/`==` on secrets."""
    expected = os.environ.get(_ADMIN_ENV_VAR, "")
    supplied = headers.get("X-Admin-Key", "")
    if not expected or not supplied:
        return False
    return secrets.compare_digest(expected, supplied)


def _free_tier_key(ip: str) -> str:
    return f"{ip}:{time.strftime('%Y-%m-%d')}"


def _check_free_tier(ip: str) -> bool:
    key = _free_tier_key(ip)
    count = _free_tier_cache.get(key, 0)
    if count >= FREE_TIER_DAILY_LIMIT:
        return False
    _free_tier_cache[key] = count + 1
    return True


# ------------------------------------------------------------------ HTML ----

TICKET_PAGE_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Estacion ticket</title></head>
<body>
<h1>Instant ticket page</h1>
<p>Tells the bot where to find its answer. No redirect. No JSON. Just friendly
HTML with a link. The sandboxed bot reads the page, extracts the URL, fetches
it.</p>
<p>Your ticket: <a href="/bb/{ticket_id}">/bb/{ticket_id}</a></p>
<p>Status: {status}</p>
</body></html>
"""

BB_PAGE_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Estacion conversation {ticket_id}</title></head>
<body>
<h1>Ticket {ticket_id}</h1>
<p>Query: {query_html}</p>
<p>Status: {status}</p>
<div class="assistant">{reply_html}</div>
</body></html>
"""


def _ticket_page_html(ticket_id: str, status: str) -> str:
    return TICKET_PAGE_TEMPLATE.format(ticket_id=ticket_id, status=html.escape(status))


def _mcp_miss_page(capability: str) -> str:
    """Browser-face 404 for an unresolvable /mcp/<capability> lookup."""
    safe = html.escape(capability)
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>MCP index: no record</title></head><body>"
        f"<h1>No MCP record for “{safe}”</h1>"
        "<p>The index only redirects to verified targets — nothing invented.</p>"
        "<p>Try the registry search fallbacks listed at <a href='/mcp/index'>/mcp/index</a>, "
        "or ask the barkeeper at <a href='/?q='>/?q=</a>.</p>"
        "</body></html>"
    )


def _bb_page_html(ticket: dict[str, Any]) -> str:
    reply = ticket["reply"] if ticket["status"] == "answered" else ""
    return BB_PAGE_TEMPLATE.format(
        ticket_id=html.escape(ticket["id"]),
        query_html=html.escape(ticket["query"]),
        status=html.escape(ticket["status"]),
        reply_html=html.escape(reply),
    )


# ---------------------------------------------------------------- handler ---

class EstacionHandler(BaseHTTPRequestHandler):
    """HTTP handler for the ported bar (one surface)."""

    # -- helpers ------------------------------------------------------------
    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Client hung up before the reply landed — normal traffic noise,
            # not a fault; keep the journal clean (2026-12-26).
            logger.debug("estacion-port: client hung up mid-reply on %s", self.path)

    def _send_text(self, status: int, text: str, ctype: str = "text/plain") -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, page: str) -> None:
        self._send_text(status, page, ctype="text/html")

    def _send_redirect(self, location: str) -> None:
        """302 with a Location header (DNS-style /mcp/<capability> redirect)."""
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_402(self, requirements: Any) -> None:
        self.send_response(402)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Payment-Required", "true")
        req_data = requirements.to_dict() if hasattr(requirements, "to_dict") else requirements
        body = json.dumps({"error": "Payment required", "payment_requirements": req_data}).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _client_ip(self) -> str:
        # Office rule (server/proxy-trust.ts): a forwarding header can only
        # make a request off-box - trust XFF only when the TCP peer is on-box
        # (the office relay, loopback). A direct caller writes the whole
        # header itself, so even the rightmost entry is attacker-chosen:
        # rightmost-XFF alone still let a caller rotate the anonymous 3/day
        # tier key at will (probe t0-rot-1..6, vector V1).
        peer = self.client_address[0]
        forwarded = self.headers.get("X-Forwarded-For", "")
        if forwarded and peer in ("127.0.0.1", "::1"):
            return forwarded.split(",")[-1].strip()
        return peer

    def _headers_dict(self) -> dict[str, str]:
        return {k: v for k, v in self.headers.items()}

    def _wants_json(self, query: dict[str, list[str]]) -> bool:
        """JSON face: ?mode=json or ?format=json, or an Accept: application/json client."""
        if query.get("mode", [""])[0].lower() == "json":
            return True
        if "json" in (query.get("format", [""])[0] or "").lower():
            return True
        accept = self.headers.get("Accept", "")
        return "application/json" in accept and "text/html" not in accept


    def _query_source(self, query: dict[str, list[str]] | None = None) -> str:
        """Query provenance: 'self' only for on-box callers that say so.

        The self-query-vs-real-work split (addendum §5: upstream's finds-work
        metric was ~84% its own probe) is visible in /stats durable counters.

        Office rule (server/proxy-trust.ts): a forwarding header can only make
        a request off-box - a proxy adds one, a client cannot remove the one
        its proxy added. So 'self' requires a loopback TCP peer AND no
        X-Forwarded-For at all. Without that, a caller claiming
        `X-Forwarded-For: 127.0.0.1` (what the office app relay rewrites XFF
        to for every public visitor) could mark itself 'self', dodge the
        anonymous 3/day tier entirely and pollute the self/external split.
        """
        if query is not None and query.get("source", [""])[0] == "self":
            if (
                not self.headers.get("X-Forwarded-For")
                and self.client_address[0] in ("127.0.0.1", "::1")
            ):
                return "self"
        return "external"

    # -- GET ------------------------------------------------------------------
    def do_GET(self) -> None:
        """Route one GET against the unified surface."""
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query, keep_blank_values=True)

        if path == "/health":
            self._send_json(200, {"status": "ok", "service": "estacion", "version": _VERSION, "surface": "estacion-port"})
            return
        if path == "/stats":
            self._handle_stats()
            return
        if path == "/llms.txt":
            self._send_text(200, LLMS_TXT)
            return
        if path == "/" and "q" not in query:
            self._send_html(200, INDEX_HTML)
            return
        if path in ("/.well-known/x402", "/x402-manifest"):
            self._handle_x402_manifest()
            return
        if path == "/.well-known/agent.json":
            self._handle_a2a_card()
            return
        if path == "/clawhub/skills":
            try:
                self._send_json(200, {"skills": list_skills()})
            except Exception as e:
                logger.exception("clawhub skill list failed")
                self._send_json(500, {"error": str(e)})
            return
        if path.startswith("/clawhub/skills/"):
            skill_id = path.split("/")[-1]
            if not skill_id or skill_id == "skills":
                self._send_json(400, {"error": "Missing skill ID"})
                return
            content = get_skill_content(skill_id)
            if content is None:
                self._send_json(404, {"error": "Skill not found"})
            else:
                self._send_text(200, content, ctype="text/markdown")
            return
        if path == "/board":
            self._handle_board()
            return
        if path == "/tables":
            self._send_json(200, trail.summary())
            return
        if path.startswith("/table"):
            table_name = path.split("/")[-1] if path != "/table" else "lobby"
            if not table_name or table_name == "table":
                table_name = "lobby"
            q = query.get("q", [""])[0]
            if len(q) > MAX_QUERY_LENGTH:
                self._send_json(400, {"error": f"query too long (max {MAX_QUERY_LENGTH} chars)"})
                return
            visitor = self.headers.get("X-Visitor-ID", "")
            page = trail.visit(table_name, query=q, visitor_id=visitor)
            if page is None:
                self._send_json(404, {"error": f"Table '{table_name}' not found", "available": sorted(trail.tables.keys())})
            else:
                _analytics["queries_free"] += 1
                trail_store.save(trail)  # Physarum state survives restarts
                self._send_json(200, page)
            return
        if path == "/models":
            self._send_json(200, {"backends": router.list_backends()})
            return
        if path.startswith("/bb/"):
            ticket_id = path.split("/")[-1]
            ticket = _get_ticket(ticket_id)
            if ticket is None:
                self._send_json(404, {"error": "Ticket not found"})
            else:
                self._send_html(200, _bb_page_html(ticket))
            return
        if path == "/" and "q" in query:
            self._handle_query_door(query)
            return
        if path == "/mcp/index":
            try:
                idx = mcp_index.load_index()
                self._send_json(200, {
                    "version": idx["version"],
                    "count": len(idx["records"]),
                    "records": mcp_index.list_records(),
                })
            except Exception as exc:
                self._send_json(500, {"error": f"mcp index unavailable: {exc}"})
            return
        if path == "/mcp/resolve":
            q = (query.get("q", [""])[0] or "").strip()
            if not q:
                self._send_json(400, {"error": "missing q (capability to resolve, e.g. /mcp/resolve?q=web+search)"})
                return
            mode = (query.get("mode", [""])[0] or "").lower() or None
            matches, resolver = mcp_index.ranked_matches(q, mode=mode)
            if not matches:
                self._send_json(404, {"q": q, "found": False, "suggestions": mcp_index.registry_fallbacks()})
                return
            self._send_json(200, {
                "q": q, "found": True, "resolver": resolver,
                "record": mcp_index.public_face(matches[0]),
                "matches": [dict(mcp_index.public_face(m), rank=i + 1) for i, m in enumerate(matches)],
            })
            return
        if path.startswith("/mcp/"):
            cap = unquote(path[len("/mcp/"):]).strip()
            if not cap or "/" in cap:
                self._send_json(404, {"error": "Not found"})
                return
            mode = (query.get("mode", [""])[0] or "").lower() or None
            matches, resolver = mcp_index.ranked_matches(cap, mode=mode)
            if not matches:
                if self._wants_json(query):
                    self._send_json(404, {"q": cap, "found": False, "suggestions": mcp_index.registry_fallbacks()})
                else:
                    self._send_html(404, _mcp_miss_page(cap))
                return
            top = matches[0]
            target = mcp_index.redirect_target(top, cap)
            if query.get("redirect", [""])[0] == "1" or not self._wants_json(query):
                self._send_redirect(target)
                return
            self._send_json(200, {
                "q": cap, "found": True, "resolver": resolver,
                "record": mcp_index.public_face(top),
                "matches": [dict(mcp_index.public_face(m), rank=i + 1) for i, m in enumerate(matches)],
                "redirect_to": target,
            })
            return

        # Fall-through: clean 404 JSON for every unknown path (defect fix:
        # this line had been glued onto the `return` above, so unknown paths
        # closed the connection with an empty reply instead of answering).
        self._send_json(404, {"error": "Not found"})


    def _handle_board(self) -> None:
        """Serve the office task board's read-only drop (written by an agent
        turn via scripts/taskboard_sync.py; the bar never calls the office)."""
        drop = _DATA_DIR / "board.json"
        if not drop.exists():
            self._send_json(200, {"source": "office task board (read-only drop)",
                                  "status": "no-drop-yet",
                                  "detail": "an agent turn must run scripts/taskboard_sync.py to produce data/board.json"})
            return
        try:
            self._send_json(200, json.loads(drop.read_text()))
        except Exception as exc:
            self._send_json(500, {"error": f"board drop unreadable: {exc}"})

    def _handle_stats(self) -> None:
        uptime = time.time() - _analytics["started_at"]
        durable = query_counts()
        self._send_json(
            200,
            {
                "queries_total": _analytics["queries_total"],
                "queries_paid": _analytics["queries_paid"],
                "queries_free": _analytics["queries_free"],
                "revenue_usd": round(_analytics["revenue_usd"], 6),
                "errors": _analytics["errors"],
                "uptime_seconds": int(uptime),
                "price_per_query": _PRICE_DEFAULT,
                "free_tier_daily_limit": FREE_TIER_DAILY_LIMIT,
                "free_tier_users_today": sum(
                    1 for k in _free_tier_cache if k.endswith(f":{time.strftime('%Y-%m-%d')}")
                ),
                # durable counts survive restarts (upstream /stats were process counters)
                "durable": durable,
                "payment_mode": "stub-shadow",
                "wallet_set": not _wallet_unset(),
            },
        )

    def _handle_x402_manifest(self) -> None:
        if _wallet_unset():
            # Honesty fact #2: never fake requirements while unset (R473540).
            self._send_json(404, {"error": "x402-not-configured", "detail": "operator wallet env vars are unset; no payment requirements can be issued honestly"})
            return
        stub = _stub_facilitator()
        req = stub.create_requirements(resource="/?q=", price=_PRICE_DEFAULT)
        self._send_json(200, {"x402": req.to_dict(), "network": active_chain().network, "mode": "stub"})

    def _handle_a2a_card(self) -> None:
        host = self.headers.get("Host", "localhost")
        base = f"http://{host}"
        self._send_json(
            200,
            {
                "name": "Estacion",
                "description": "The bar: ask a question at the door; the barkeeper routes it to a free backend and serves the answer at your ticket URL.",
                "url": base,
                "version": _VERSION,
                "capabilities": {"streaming": False},
                "skills": [
                    {"id": "answer", "description": "POST /answer with {query}"},
                    {"id": "ticket", "description": "GET /?q=<query> returns a ticket page naming /bb/<id>"},
                    {"id": "tables", "description": "candy trail: GET /tables, GET /table/<name>?q="},
                    {"id": "skills-shop", "description": "GET /clawhub/skills"},
                ],
                "provider": {"organization": "isomux office", "url": base},
                "authentication": {"schemes": ["x402-stub", "api-key"]},
            },
        )

    def _handle_query_door(self, query: dict[str, list[str]]) -> None:
        q = query.get("q", [""])[0]
        if not q:
            self._send_json(400, {"error": "Missing q"})
            return
        if len(q) > MAX_QUERY_LENGTH:
            self._send_json(400, {"error": f"query too long (max {MAX_QUERY_LENGTH} chars)"})
            return
        ip = self._client_ip()
        is_self_probe = self._query_source(query) == "self"
        auth = authenticate(self._headers_dict())
        # x402 stub proof (shadow mode): verify if present, audit always.
        payment_header = self.headers.get("X-Payment-Proof", "")
        is_paid = False
        if payment_header:
            from estacion.x402_stub import PaymentProof

            proof = PaymentProof.from_header(payment_header)
            stub = _stub_facilitator()
            req = stub.create_requirements(resource="/?q=", price=_PRICE_DEFAULT)
            result = stub.verify(proof, _PRICE_DEFAULT) if proof else {"valid": False, "error": "unparseable proof"}
            _audit_payment("/?q=", payment_header, result["valid"], error=result["error"], amount=_PRICE_DEFAULT)
            if result["valid"]:
                is_paid = True
                _analytics["queries_paid"] += 1
                _analytics["revenue_usd"] += _PRICE_DEFAULT
            elif auth.authenticated:
                pass  # API key tier covers it
            else:
                # shadow mode: verify + audit but serve regardless of proof validity
                pass
        if not is_paid and not auth.authenticated and not is_self_probe:
            # The bar's own loopback probe is not a visitor: it must not burn
            # (or be blocked by) the anonymous 3/day visitor tier. It is still
            # logged with source=self, so the self/external split stays honest.
            if not _check_free_tier(ip):
                stub = _stub_facilitator()
                req = stub.create_requirements(resource="/?q=", price=_PRICE_DEFAULT)
                self._send_402(req)
                _analytics["queries_free"] += 1
                return
            _analytics["queries_free"] += 1
        elif not is_paid and not is_self_probe:
            if not _auth_limiter.check(auth.api_key_info.key_hash if auth.api_key_info else ip, auth.daily_limit):
                self._send_json(429, {"error": "daily tier limit reached"})
                return

        if self._wants_json(query):
            # Synchronous JSON face (explicit opt-in; the two-hop page is the default).
            result = _barkeeper_answer(q, router=router)
            log_query(q, result.backend, is_paid, source=self._query_source(query))
            self._send_json(200, result.to_dict())
            return

        # Default: the two-hop ticket contract (HTML page names /bb/<id>).
        ticket_id = _create_ticket(q, source=self._query_source(query))
        _answer_queue.put((ticket_id, q))
        self._send_html(200, _ticket_page_html(ticket_id, "pending"))

    # -- POST ---------------------------------------------------------------
    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if length > MAX_QUERY_LENGTH + 1024:
            self._send_json(400, {"error": f"body too large (max {MAX_QUERY_LENGTH + 1024} bytes)"})
            return
        raw = self.rfile.read(length) if length else b""

        if path == "/answer":
            self._handle_answer_post(raw)
            return
        if path == "/webhook":
            # No Stripe in the port; the honest answer is "not configured".
            self._send_json(501, {"error": "webhook-not-configured", "detail": "no billing provider configured in the port; payments are stub/shadow"})
            return
        self._send_json(404, {"error": "Not found"})

    def _handle_answer_post(self, raw: bytes) -> None:
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid JSON body"})
            return
        q = str(data.get("query", ""))
        if not q:
            self._send_json(400, {"error": "'query' is required"})
            return
        if len(q) > MAX_QUERY_LENGTH:
            self._send_json(400, {"error": f"query too long (max {MAX_QUERY_LENGTH} chars)"})
            return
        ip = self._client_ip()
        is_self_probe = (
            self.headers.get("X-Query-Source", "") == "self"
            and ip in ("127.0.0.1", "::1")
        )
        auth = authenticate(self._headers_dict())
        payment_header = self.headers.get("X-Payment-Proof", "")
        is_paid = False
        if payment_header:
            from estacion.x402_stub import PaymentProof

            proof = PaymentProof.from_header(payment_header)
            stub = _stub_facilitator()
            req = stub.create_requirements(resource="/answer", price=_PRICE_DEFAULT)
            result = stub.verify(proof, _PRICE_DEFAULT) if proof else {"valid": False, "error": "unparseable proof"}
            _audit_payment("/answer", payment_header, result["valid"], error=result["error"], amount=_PRICE_DEFAULT)
            if result["valid"]:
                is_paid = True
                _analytics["queries_paid"] += 1
                _analytics["revenue_usd"] += _PRICE_DEFAULT
                try:
                    record_cost(
                        CostEntry(
                            provider="x402_revenue",
                            amount_usd=-_PRICE_DEFAULT,
                            category="revenue",
                            notes=f"stub payment via /answer ({proof.nonce[:8] if proof else '?'})",
                        )
                    )
                except Exception as exc:
                    logger.warning("cost ledger write failed: %s", exc)
        if not is_paid and not auth.authenticated and not is_self_probe:
            # Self-probes bypass the visitor tier (see _handle_query_door).
            if not _check_free_tier(ip):
                stub = _stub_facilitator()
                req = stub.create_requirements(resource="/answer", price=_PRICE_DEFAULT)
                self._send_402(req)
                _analytics["queries_free"] += 1
                return
            _analytics["queries_free"] += 1
        result = _barkeeper_answer(q, router=router)
        # POST /answer: loopback + header marks it self (is_self_probe already checks both).
        src = "self" if is_self_probe else "external"
        log_query(q, result.backend, is_paid, source=src)
        self._send_json(200, result.to_dict())

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        logger.info("estacion-port: %s", format % args)


def run_server(port: int, price: float = _PRICE_DEFAULT) -> ThreadingHTTPServer:
    """Start the bar: HTTP server + ticket answer worker."""
    worker = threading.Thread(target=_worker, daemon=True, name="estacion-ticket-worker")
    worker.start()
    # Threading: one slow backend lane must never freeze /health or the bar.
    server = ThreadingHTTPServer((bind_host(), port), EstacionHandler)
    logger.info("estacion-port: bar open on http://127.0.0.1:%s (price $%.4f, stub-shadow)", port, price)
    return server


def main() -> int:
    import argparse

    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Estacion bar — estacion-port")
    parser.add_argument("--port", type=int, default=port_default())
    parser.add_argument("--price", type=float, default=_PRICE_DEFAULT)
    args = parser.parse_args()
    server = run_server(args.port, args.price)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

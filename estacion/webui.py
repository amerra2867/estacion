"""HTML pages for Estacion's human surface.

The deep-ink "SIORB" feel (three drifting blurred ink blobs, serif display
numerals, a quiet UTC clock + status pill HUD, restrained palette, clean
cards) lives entirely in packaged, stdlib-served assets: ``estacion/web/theme.css``
and ``estacion/web/mark.svg``. They are read through
``estacion.paths.asset_path`` so wheel, sdist and checkout installs all carry
and resolve them identically. No external fonts, CDNs or images are referenced
inline or remotely.

Behaviour contracts stay locked elsewhere: GET /?q= names /bb/<id> with a
plain <a href>; /bb/<id> carries the reply inside <div class="assistant">.
Every interpolated value is html-escaped and never sliced.
"""
from __future__ import annotations

import html
from datetime import UTC, datetime
from functools import cache

from estacion.paths import asset_path

_CLOCK_JS = (
    "(function(){"
    "var e=document.getElementById('clock');if(!e)return;"
    "function p(n){return (n<10?'0':'')+n}"
    "function t(){var d=new Date();"
    "e.textContent=p(d.getUTCHours())+':'+p(d.getUTCMinutes())+' UTC'}"
    "t();setInterval(t,15000);"
    "})();"
)


@cache
def _asset(*parts: str) -> str:
    """Read an in-package web asset (fails loudly through asset_path)."""
    return asset_path("web", *parts).read_text(encoding="utf-8")


def _utc_hm() -> str:
    return datetime.now(UTC).strftime("%H:%M")


def _page(*, title: str, content: str, pill: str, pill_class: str) -> str:
    """Wrap one page body in the shared ink/HUD shell."""
    css = _asset("theme.css")
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        "<style>\n"
        f"{css}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="ink" aria-hidden="true"><i class="b1"></i><i class="b2"></i><i class="b3"></i></div>\n'
        f'<div class="hud clock" id="clock">{_utc_hm()} UTC</div>\n'
        '<div class="hud tools">\n'
        '  <span class="label">estacion-port</span>\n'
        f'  <span class="pill {html.escape(pill_class)}"><i class="dot"></i>{html.escape(pill)}</span>\n'
        "</div>\n"
        f"{content}\n"
        f"<script>{_CLOCK_JS}</script>\n"
        "</body>\n"
        "</html>\n"
    )


def _brand(subtitle: str, *, show_map_nav: bool = True) -> str:
    mark = _asset("mark.svg")
    nav = ""
    if show_map_nav:
        nav = (
            '  <nav class="nav" aria-label="bar surfaces">\n'
            '    <a href="/llms.txt">/llms.txt</a>\n'
            '    <a href="/tables">/tables</a>\n'
            '    <a href="/models">/models</a>\n'
            '    <a href="/clawhub/skills">/clawhub/skills</a>\n'
            '    <a href="/board">/board</a>\n'
            '    <a href="/health">/health</a>\n'
            "  </nav>\n"
        )
    return (
        '<header class="brand">\n'
        f'  <span class="mark">{mark}</span>\n'
        "  <div>\n"
        '    <h1>Estacion</h1>\n'
        f'    <p class="tag">{html.escape(subtitle)}</p>\n'
        "  </div>\n"
        f"{nav}"
        "</header>\n"
    )


def _footer(version: str | None = None) -> str:
    label = "estacion-port" if not version else f"estacion-port · v{html.escape(str(version))}"
    return (
        '<footer class="foot">\n'
        f"  <span>{label}</span>\n"
        "  <span class=\"rule\">Free tier: 3 queries/day. The bar tells you what your drink costs before you order it.</span>\n"
        "</footer>\n"
    )


def render_index(stats: dict) -> str:
    """Landing page: live hero counters, ask-the-bar form, cards to surfaces."""
    queries = int(stats.get("queries", 0))
    tickets = int(stats.get("tickets", 0))
    tables = int(stats.get("tables", 0))
    skills = int(stats.get("skills", 0))
    payment_mode = str(stats.get("payment_mode", "stub-shadow"))
    wallet_set = bool(stats.get("wallet_set", False))
    payment_sub = "wallet set · stub" if wallet_set else "wallet unset · honest 404"
    version = stats.get("version", "0.0.0")
    status = str(stats.get("status", "ok"))

    cards = (
        '<section class="sect" aria-label="surfaces">\n'
        "  <h2>Rooms</h2>\n"
        '  <div class="cards">\n'
        '    <a class="card" href="/llms.txt"><span class="card-title">Start at /llms.txt</span>'
        '<span class="card-hint">the bar\'s own map — every surface on one page</span></a>\n'
        '    <a class="card" href="/?q=Hello%2C%20barkeep%20%E2%80%94%20what%20is%20this%20place%3F">'
        '<span class="card-title">The ticket door</span>'
        '<span class="card-hint"><code>GET /?q=&lt;query&gt;</code> — the two-hop ticket page naming '
        "<code>/bb/&lt;id&gt;</code></span></a>\n"
        '    <a class="card" href="/table/lobby"><span class="card-title">The lobby table</span>'
        '<span class="card-hint">walk the candy trail — each hop is one useful GET</span></a>\n'
        '    <a class="card" href="/tables"><span class="card-title">The tables</span>'
        '<span class="card-hint">candy-trail summary — every table on the crawl</span></a>\n'
        '    <a class="card" href="/models"><span class="card-title">The models</span>'
        '<span class="card-hint">free lanes the barkeeper routes across</span></a>\n'
        '    <a class="card" href="/clawhub/skills"><span class="card-title">The gift shop</span>'
        '<span class="card-hint">skills the bar serves to visiting agents</span></a>\n'
        '    <a class="card" href="/mcp/index"><span class="card-title">MCP link index</span>'
        '<span class="card-hint">DNS-style capability lookup — local tools + verified external MCPs</span></a>\n'
        '    <a class="card" href="/board"><span class="card-title">The office board</span>'
        '<span class="card-hint">the office task board, read-only</span></a>\n'
        '    <a class="card" href="/health"><span class="card-title">Health</span>'
        '<span class="card-hint">status, version, surface</span></a>\n'
        "  </div>\n"
        "</section>\n"
    )

    content = (
        '<main class="wrap">\n'
        f"{_brand('the bar · one HTTP surface')}"
        '<section class="hero" aria-label="the bar at a glance">\n'
        '  <div class="nums">\n'
        f'    <div class="num"><div class="big">{queries}</div><div class="cap">durable queries</div>'
        '<div class="sub">all time · survives restarts</div></div>\n'
        f'    <div class="num"><div class="big">{tickets}</div><div class="cap">tickets</div>'
        '<div class="sub">two-hop doors opened</div></div>\n'
        f'    <div class="num"><div class="big">{tables}</div><div class="cap">tables</div>'
        '<div class="sub">candy trail</div></div>\n'
        f'    <div class="num"><div class="big">{skills}</div><div class="cap">skills</div>'
        '<div class="sub">in the gift shop</div></div>\n'
        f'    <div class="num"><div class="big word">{html.escape(payment_mode)}</div>'
        f'<div class="cap">payment mode</div><div class="sub">{html.escape(payment_sub)}</div></div>\n'
        "  </div>\n"
        "</section>\n"
        '<section class="panel ask" aria-label="ask the bar">\n'
        "  <h2>Ask the bar</h2>\n"
        '  <form method="get" action="/">\n'
        '    <label class="sr-only" for="q">ask the bar</label>\n'
        '    <input id="q" name="q" type="text" placeholder="Ask the bar — what is this place?"'
        ' autocomplete="off" maxlength="8192">\n'
        '    <button type="submit">Ask</button>\n'
        "  </form>\n"
        '  <p class="hint">The ticket door: <code>GET /?q=&lt;query&gt;</code>. Your ticket page names '
        "your <code>/bb/&lt;id&gt;</code> URL, where the answer appears.</p>\n"
        "</section>\n"
        f"{cards}"
        f"{_footer(version)}"
        "</main>"
    )
    return _page(title="Estacion — the bar", content=content, pill=status, pill_class="")


def render_ticket(ticket_id: str, status: str = "pending", query: str = "") -> str:
    """Two-hop ticket door page: names /bb/<id> with a plain link, never JSON."""
    tid = html.escape(ticket_id)
    st = html.escape(status)
    query_block = f'<p class="query">{html.escape(query)}</p>\n' if query else ""
    content = (
        '<main class="wrap narrow">\n'
        f"{_brand('ticket door', show_map_nav=False)}"
        '<section class="panel">\n'
        f'  <p class="kicker">ticket · {st}</p>\n'
        '  <h2 class="serif">Your ticket is open</h2>\n'
        f"  {query_block}"
        f'  <p class="ticket-link">Your ticket: <a href="/bb/{tid}">/bb/{tid}</a></p>\n'
        '  <p class="hint">The bot reads this page, follows the link, and the barkeeper\'s answer '
        "appears there as it lands. No redirect. No JSON — just friendly HTML with a link.</p>\n"
        "</section>\n"
        f"{_footer()}"
        "</main>"
    )
    return _page(title="Estacion ticket", content=content, pill=status, pill_class="pending")


def render_conversation(ticket: dict) -> str:
    """Ticket conversation page: the answer lives in <div class="assistant">."""
    ticket_id = str(ticket.get("id", ""))
    status = str(ticket.get("status", "pending"))
    reply = ticket["reply"] if status == "answered" else ""
    tid = html.escape(ticket_id)
    st = html.escape(status)
    pill_class = "answered" if status == "answered" else "pending"
    status_line = (
        f"status: {st} · ticket /bb/{tid}"
        if status == "answered"
        else "status: pending — the barkeeper is routing your question; refresh in a moment."
    )
    content = (
        '<main class="wrap narrow">\n'
        f"{_brand('conversation', show_map_nav=False)}"
        '<section class="panel">\n'
        f'  <p class="kicker">ticket {tid} · {st}</p>\n'
        '  <h2 class="serif">Conversation</h2>\n'
        f'  <p class="query">{html.escape(str(ticket.get("query", "")))}</p>\n'
        '  <div class="answer-label">assistant</div>\n'
        f'  <div class="assistant">{html.escape(reply)}</div>\n'
        f'  <p class="status-line">{status_line}</p>\n'
        "</section>\n"
        f"{_footer()}"
        "</main>"
    )
    text = f"Estacion conversation {ticket_id}"
    return _page(title=text, content=content, pill=status, pill_class=pill_class)


def render_not_found(path: str = "") -> str:
    """Simple styled 404 page for browser navigations (JSON 404 stays default)."""
    where = html.escape(path) if path else "this path"
    content = (
        '<main class="wrap narrow">\n'
        f"{_brand('404', show_map_nav=False)}"
        '<section class="panel">\n'
        '  <p class="kicker">404 · not found</p>\n'
        '  <div class="big404">404</div>\n'
        '  <h2 class="serif">Off the map</h2>\n'
        f'  <p class="query">Nothing is poured at <code>{where}</code>.</p>\n'
        '  <p class="hint">Try the <a href="/">bar</a> or the map at <a href="/llms.txt">/llms.txt</a>.</p>\n'
        "</section>\n"
        '<footer class="foot"><span>estacion-port</span><span class="rule">404 — nothing on this route.</span></footer>\n'
        "</main>"
    )
    return _page(title="Estacion — 404", content=content, pill="not found", pill_class="pending")

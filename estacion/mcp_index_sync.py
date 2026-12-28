"""estacion.mcp_index_sync — refresh the MCP capability zone from public sources.

Member directive 17:39Z addendum (1): scan existing MCP indexes/registries and
merge/refresh estacion/data/mcp_index.json. Rules carved in stone:

- never invent: a record enters the zone only when a fetch returned REAL
  structured data naming it (the official reference repo's contents API, or a
  registry endpoint that answered with JSON);
- honest failures: a source that errors, blocks, or serves non-JSON is
  reported as ``unavailable`` for this run — the run still succeeds;
- keep unverified: fallback records whose source is unavailable keep their
  status; nothing is upgraded without confirmation;
- dedupe: by normalized id and normalized URL (trailing slash / www. folded);
- bounded: per-fetch timeout, per-source entry cap;
- atomic write: tmp file + os.replace, and ``dry_run`` touches nothing.

Fetches go through ``_http_get_json`` so tests can mock the seam hermetically.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from estacion.mcp_index import normalize
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_S = 20
MAX_PER_SOURCE = 25
USER_AGENT = "estacion-mcp-index-sync/1.0 (office bar; contact: repo issues)"

REFERENCE_REPO = "modelcontextprotocol/servers"


def _http_get_json(url: str, timeout: int = FETCH_TIMEOUT_S) -> JsonDict | list:
    """One bounded JSON GET. Raises on any failure — callers report honestly."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw)


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ sources ----
def fetch_reference_servers(http=None, base_url: str = "https://api.github.com", timeout: int = FETCH_TIMEOUT_S) -> JsonDict:
    """Official reference servers from modelcontextprotocol/servers (contents API).

    The directory listing IS the verification: every entry names a real,
    maintained reference server. Returns ``{"status": "ok", "records": [...]}``
    or ``{"status": "unavailable", "detail": ...}``.
    """
    get = http or _http_get_json
    try:
        items = get(f"{base_url}/repos/{REFERENCE_REPO}/contents/src", timeout=timeout)
    except Exception as exc:  # network, HTTP, JSON — all honest failures
        return {"status": "unavailable", "detail": f"{type(exc).__name__}: {exc}"}
    if not isinstance(items, list):
        return {"status": "unavailable", "detail": "unexpected payload (not a listing)"}
    today = _today()
    records: list[JsonDict] = []
    for item in items[:MAX_PER_SOURCE]:
        name = str(item.get("name") or "")
        if item.get("type") != "dir" or not name:
            continue
        records.append({
            "id": f"mcp-ref-{normalize(name).replace(' ', '-')}",
            "capability": f"{name} (official MCP reference server)",
            "aliases": [name],
            "summary": f"Official {name} reference MCP server maintained in {REFERENCE_REPO}.",
            "keywords": [name, "reference", "official", "mcp"],
            "kind": "external",
            "url": f"https://github.com/{REFERENCE_REPO}/tree/main/src/{name}",
            "source": f"github contents API for {REFERENCE_REPO} (verified live {today})",
            "verified_at": today,
            "status": "verified",
            "ttl_days": 30,
        })
    return {"status": "ok", "records": records}


def fetch_registry_search(name: str, listing_url: str, http=None, timeout: int = FETCH_TIMEOUT_S) -> JsonDict:
    """Try a registry listing endpoint; ONLY structured JSON may yield records.

    Registries without a machine-readable listing (or that block us) come back
    ``unavailable`` — their fallback records in the zone simply stay as they are.
    """
    get = http or _http_get_json
    try:
        data = get(listing_url, timeout=timeout)
    except Exception as exc:
        return {"status": "unavailable", "detail": f"{type(exc).__name__}: {exc}"}
    if not isinstance(data, list):
        return {"status": "unavailable", "detail": "no JSON listing at this endpoint"}
    today = _today()
    records: list[JsonDict] = []
    for entry in data[:MAX_PER_SOURCE]:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("name") or entry.get("title") or "").strip()
        url = str(entry.get("url") or entry.get("externalUrl") or "").strip()
        if not title or not url.startswith("http"):
            continue  # nothing real named — never invent
        records.append({
            "id": f"registry-{normalize(name).replace(' ', '-')}-{normalize(title).replace(' ', '-')[:40]}",
            "capability": f"{title} (listed on {name})",
            "aliases": [title],
            "summary": f"MCP listed on the {name} registry; existence confirmed by its listing JSON on {today}.",
            "keywords": [title, name, "mcp"],
            "kind": "external",
            "url": url,
            "source": f"{name} listing JSON (fetched {today}; existence evidence only)",
            "verified_at": today,
            "status": "unverified",  # a listing proves existence, not quality
            "ttl_days": 30,
        })
    return {"status": "ok", "records": records}


SOURCES: list[dict] = [
    {"id": "modelcontextprotocol-reference", "fetch": fetch_reference_servers},
    {"id": "smithery", "fetch": lambda http=None, timeout=FETCH_TIMEOUT_S: fetch_registry_search("smithery", "https://smithery.ai/api/servers", http=http, timeout=timeout)},
    {"id": "glama", "fetch": lambda http=None, timeout=FETCH_TIMEOUT_S: fetch_registry_search("glama", "https://glama.ai/api/mcp/v1/servers", http=http, timeout=timeout)},
    {"id": "mcpso", "fetch": lambda http=None, timeout=FETCH_TIMEOUT_S: fetch_registry_search("mcpso", "https://mcp.so/api/servers", http=http, timeout=timeout)},
]


# -------------------------------------------------------------------- merge ----
def _norm_url(url: str) -> str:
    u = url.strip().lower()
    if u.startswith("https://www."):
        u = u[len("https://www."):]
    if u.startswith("http://www."):
        u = u[len("http://www."):]
    return u.rstrip("/")


def refresh(records: list[JsonDict], results: list[JsonDict], today: str | None = None) -> dict:
    """Merge fetch results into the zone's records. Never invents, never upgrades
    without confirmation, dedupes by id and URL. Returns a change report."""
    today = today or _today()
    by_id = {normalize(r["id"]): r for r in records}
    by_url = {_norm_url(r["url"]): r for r in records}
    added: list[str] = []
    updated: list[str] = []
    seen_urls: set[str] = set()

    for res in results:
        if res.get("status") != "ok":
            continue  # unavailable sources contribute nothing this run
        for rec in res.get("records", []):
            if not isinstance(rec, dict):
                continue
            nid_raw, nurl_raw = rec.get("id"), rec.get("url")
            if not isinstance(nid_raw, str) or not nid_raw or not isinstance(nurl_raw, str) or not nurl_raw:
                continue  # malformed fetched record — never crash, never invent
            if not nurl_raw.startswith(("http://", "https://")):
                continue  # a zone record's url must be a real URL
            nid = normalize(nid_raw)
            nurl = _norm_url(nurl_raw)
            if nurl in by_url or nurl in seen_urls or nid in by_id:
                seen_urls.add(nurl)
                continue
            existing = by_url.get(nurl) or by_id.get(nid)
            if existing is not None:
                seen_urls.add(nurl)
                continue
            records.append(dict(rec))
            by_id[nid] = records[-1]
            by_url[nurl] = records[-1]
            added.append(rec["id"])

    # confirmations: a fetched record whose URL matches an existing zone entry
    # refreshes that entry's verification (never its user-authored fields)
    confirmed = {
        _norm_url(r["url"]): r
        for res in results if res.get("status") == "ok"
        for r in res.get("records", [])
        if isinstance(r, dict) and isinstance(r.get("url"), str) and r.get("url")
    }
    for nurl, rec in confirmed.items():
        existing = by_url.get(nurl)
        if existing is None or existing["id"] == rec["id"]:
            continue
        existing["verified_at"] = rec["verified_at"]
        existing["source"] = rec["source"]
        if rec["status"] == "verified" and existing["status"] == "unverified":
            existing["status"] = "verified"
        updated.append(existing["id"])

    return {"added": sorted(set(added)), "updated": sorted(set(updated)), "total": len(records), "today": today}


def run_sync(zone: dict, sources: list[dict] | None = None, http=None) -> dict:
    """Fetch every source (honest per-source reports) and merge into ``zone``."""
    reports = []
    results = []
    for src in (sources or SOURCES):
        res = src["fetch"](http=http)  # type: ignore[operator]
        res = dict(res, source=src["id"])
        reports.append(res)
        results.append(res)
    change = refresh(zone["records"], results)
    return {"reports": reports, "change": change}


def atomic_write_index(path: Path, zone: dict) -> None:
    """Write the zone atomically (tmp file + os.replace)."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".mcp_index-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(zone, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

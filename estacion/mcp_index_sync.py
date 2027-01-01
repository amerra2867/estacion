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

Fetches go through ``_http_get_json`` (JSON) or ``_http_get_text`` (XML
sitemaps) so tests can mock the seams hermetically.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from estacion.mcp_index import normalize
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_S = 20
MAX_PER_SOURCE = 25
USER_AGENT = "estacion-mcp-index-sync/1.0 (office bar; contact: repo issues)"

REFERENCE_REPO = "modelcontextprotocol/servers"
# The official MCP registry: a keyless, documented JSON listing of published
# servers (OpenAPI at /openapi.json), fetched live 2026-12-31.
OFFICIAL_REGISTRY_URL = "https://registry.modelcontextprotocol.io/v0.1/servers"
# mcp.so publishes its server pages as a sitemap section — the machine-readable
# listing its own robots.txt points at (fetched live 2026-12-31).
MCPSO_SITEMAP_URL = "https://mcp.so/sitemap.xml?section=servers"


def _http_get_json(url: str, timeout: int = FETCH_TIMEOUT_S) -> JsonDict | list:
    """One bounded JSON GET. Raises on any failure — callers report honestly."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw)


def _http_get_text(url: str, timeout: int = FETCH_TIMEOUT_S, accept: str = "application/xml,text/xml;q=0.9") -> str:
    """One bounded text GET (XML sitemaps). Raises on any failure — callers report honestly."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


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


def _bounded_sample(items: list, cap: int = MAX_PER_SOURCE) -> list:
    """At most ``cap`` items, spread across the whole listing.

    A plain ``[:cap]`` slice of a sorted listing keeps the same alphabetic
    slice forever, so the zone would only ever see one corner of it. Stepping
    through the listing keeps the cap while covering it evenly, and it stays
    deterministic for an unchanged listing.
    """
    if cap <= 0 or len(items) <= cap:
        return list(items)
    step = len(items) / cap
    return [items[int(i * step)] for i in range(cap)]


def _entry_fields(entry: dict) -> tuple[str, str, str]:
    """The stable identifier, the human label and a real URL of one listing entry.

    Handles a flat entry (``{"name", "url"}``) and the official registry's
    nested one (``{"server": {"name", "websiteUrl", ...}}``). A missing name or
    a missing URL yields an empty string — the caller then skips the entry
    rather than inventing a capability.
    """
    server = entry.get("server") if isinstance(entry.get("server"), dict) else entry
    ident = str(server.get("name") or "").strip()
    label = str(server.get("title") or "").strip()
    if not ident and not label:
        return "", "", ""
    ident = ident or label
    label = label or ident
    candidates: list[str] = []
    for key in ("url", "externalUrl", "websiteUrl"):
        value = server.get(key)
        if isinstance(value, str) and value.startswith("http"):
            candidates.append(value)
    repository = server.get("repository")
    if isinstance(repository, dict):
        value = repository.get("url")
        if isinstance(value, str) and value.startswith("http"):
            candidates.append(value)
    remotes = server.get("remotes")
    if isinstance(remotes, list):
        for remote in remotes:
            if isinstance(remote, dict):
                value = remote.get("url")
                if isinstance(value, str) and value.startswith("http"):
                    candidates.append(value)
    return ident, label, (candidates[0] if candidates else "")


def fetch_registry_search(name: str, listing_url: str, http=None, timeout: int = FETCH_TIMEOUT_S,
                          record_status: str = "unverified") -> JsonDict:
    """Try a registry listing endpoint; ONLY structured JSON may yield records.

    The payload may be a JSON list or the official registry's ``{"servers": [...]}``
    object. Registries without a machine-readable listing (or that block us)
    come back ``unavailable`` — their fallback records in the zone simply stay
    as they are. ``record_status`` marks what a listing proves: ``unverified``
    (a listing proves existence, not quality) or ``verified`` for an
    authoritative registry that publishes the entry itself.
    """
    get = http or _http_get_json
    try:
        data = get(listing_url, timeout=timeout)
    except Exception as exc:
        return {"status": "unavailable", "detail": f"{type(exc).__name__}: {exc}"}
    if isinstance(data, dict):
        entries = data.get("servers")
    elif isinstance(data, list):
        entries = data
    else:
        entries = None
    if not isinstance(entries, list):
        return {"status": "unavailable", "detail": "no JSON listing at this endpoint"}
    today = _today()
    records: list[JsonDict] = []
    for entry in _bounded_sample(entries, MAX_PER_SOURCE):
        if not isinstance(entry, dict):
            continue
        ident, label, url = _entry_fields(entry)
        if not ident or not url.startswith("http"):
            continue  # nothing real named — never invent
        slug = normalize(ident).replace(" ", "-")
        aliases = [ident] if ident == label else [ident, label]
        keywords = list(dict.fromkeys([ident, label, name, "mcp"]))
        published = record_status == "verified"
        records.append({
            "id": f"registry-{normalize(name).replace(' ', '-')}-{slug[:40]}",
            "capability": f"{label} (listed on {name})",
            "aliases": aliases,
            "summary": (f"Published in the {name} registry; its listing JSON named this entry on {today}."
                        if published else
                        f"MCP listed on the {name} registry; existence confirmed by its listing JSON on {today}."),
            "keywords": keywords,
            "kind": "external",
            "url": url,
            "source": (f"{name} listing JSON (fetched {today}; published entry)" if published
                       else f"{name} listing JSON (fetched {today}; existence evidence only)"),
            "verified_at": today,
            "status": record_status,
            "ttl_days": 30,
        })
    return {"status": "ok", "records": records}


def fetch_sitemap_servers(name: str, sitemap_url: str, path_prefix: str = "/servers/",
                           http=None, timeout: int = FETCH_TIMEOUT_S) -> JsonDict:
    """Machine-readable listing from an XML sitemap (mcp.so publishes one).

    A sitemap names real pages; that is existence evidence, not quality, so the
    records stay ``unverified``. Anything that is not a listed server page is
    skipped — never invented.
    """
    get = http or _http_get_text
    try:
        raw = get(sitemap_url, timeout=timeout)
    except Exception as exc:
        return {"status": "unavailable", "detail": f"{type(exc).__name__}: {exc}"}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {"status": "unavailable", "detail": f"XML parse error: {exc}"}
    today = _today()
    records: list[JsonDict] = []
    candidates: list[tuple[str, str]] = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "url":
            continue
        loc = None
        for child in element:
            if child.tag.rsplit("}", 1)[-1] == "loc":
                loc = child
                break
        if loc is None or not isinstance(loc.text, str):
            continue
        link = loc.text.strip()
        if not link.startswith("http"):
            continue
        path = urlsplit(link).path
        if not path.startswith(path_prefix):
            continue  # not a server page — no capability named
        slug = path[len(path_prefix):].strip("/")
        if not slug or "/" in slug:
            continue
        candidates.append((link, slug))
    for link, slug in _bounded_sample(candidates, MAX_PER_SOURCE):
        records.append({
            "id": f"registry-{normalize(name).replace(' ', '-')}-{normalize(slug).replace(' ', '-')[:40]}",
            "capability": f"{slug} (listed on {name})",
            "aliases": [slug],
            "summary": f"MCP server page listed on {name}'s sitemap; existence confirmed by the sitemap on {today}.",
            "keywords": list(dict.fromkeys([slug, name, "mcp"])),
            "kind": "external",
            "url": link,
            "source": f"{name} sitemap listing (fetched {today}; existence evidence only)",
            "verified_at": today,
            "status": "unverified",  # a listing proves existence, not quality
            "ttl_days": 30,
        })
    if not records:
        return {"status": "unavailable", "detail": f"no {path_prefix} entries in the sitemap"}
    return {"status": "ok", "records": records}


# Sources whose public machine endpoint was researched on 2026-12-31 and found
# unusable are deliberately NOT listed here — the list stops promising scans
# that can never succeed (docs/MCP-INDEX.md carries the measurements):
#   smithery — robots.txt disallows /api/, every /api/ path answers 404, and
#              its sitemap lists no per-server pages.
#   glama    — /api/mcp/v1/servers answers 401: it needs an API key the office
#              does not hold, so it is not a public machine endpoint.
SOURCES: list[dict] = [
    {"id": "modelcontextprotocol-reference", "fetch": fetch_reference_servers},
    {"id": "mcp-registry-official", "fetch": lambda http=None, timeout=FETCH_TIMEOUT_S: fetch_registry_search(
        "official MCP registry", OFFICIAL_REGISTRY_URL, http=http, timeout=timeout, record_status="verified")},
    {"id": "mcpso", "fetch": lambda http=None, timeout=FETCH_TIMEOUT_S: fetch_sitemap_servers(
        "mcpso", MCPSO_SITEMAP_URL, http=http, timeout=timeout)},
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
    confirmed: dict[str, JsonDict] = {}
    for res in results:
        if res.get("status") != "ok":
            continue
        for r in res.get("records", []):
            if not (isinstance(r, dict) and isinstance(r.get("url"), str) and r.get("url")):
                continue
            key = _norm_url(r["url"])
            current = confirmed.get(key)
            # A verified entry always wins the slot: an unverified listing from
            # another source must not shadow it and skip the upgrade.
            if current is None or (r.get("status") == "verified" and current.get("status") != "verified"):
                confirmed[key] = r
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

"""estacion.mcp_index — DNS-style MCP capability index (member directive 17:31Z).

The zone (`estacion/data/mcp_index.json`, human-readable twin
`mcp_index.zone`) maps capability queries to records: local bar surfaces,
external MCP targets verified live, and registry-search fallbacks so lookups
for capabilities we do not host still resolve — a redirect, never a
fabrication.

Resolution is deterministic:
  tier 1 — exact normalized match on record id, alias or capability
  tier 2 — token/prefix: alias or capability starts with the query (or the
           query starts with it), minimum 3 normalized chars
  tier 3 — keyword overlap (query tokens vs record keywords + alias tokens)
Ties break by (tier, -score, id) — stable and testable.

Registry fallback records carry `redirect` with a `{query}` placeholder;
`redirect_target(record, query)` substitutes it. Absolute imports only; no
absolute path literals (guard: scripts/check_no_abs_paths.py).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from estacion.paths import asset_path
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = (
    "id",
    "capability",
    "aliases",
    "summary",
    "keywords",
    "kind",
    "url",
    "source",
    "verified_at",
    "status",
    "ttl_days",
)
_KINDS = ("local", "external")
_STATUSES = ("verified", "unverified")

_CACHE: dict | None = None
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------- loading ----
def index_file() -> Path:
    """The zone file: ESTACION_MCP_INDEX override, else the packaged asset."""
    override = os.environ.get("ESTACION_MCP_INDEX")
    if override:
        return Path(override)
    return asset_path("data", "mcp_index.json")


def load_index(refresh: bool = False) -> dict:
    """Load and validate the zone. Cached in-process; refresh=True reloads.

    Raises FileNotFoundError (asset sentinel) or ValueError (schema) loudly —
    a broken zone must never resolve as empty.
    """
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE
    path = index_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ValueError(f"mcp_index: zone {path} has no records list")
    if "version" not in data:
        raise ValueError(f"mcp_index: zone {path} missing version")
    for rec in data["records"]:
        _validate_record(rec, path)
    _CACHE = data
    return data


def _validate_record(rec: JsonDict, path: Path) -> None:
    missing = [f for f in REQUIRED_FIELDS if f not in rec]
    if missing:
        raise ValueError(f"mcp_index: record {rec.get('id', '?')} in {path} missing {missing}")
    if rec["kind"] not in _KINDS:
        raise ValueError(f"mcp_index: record {rec['id']} bad kind {rec['kind']!r}")
    if rec["status"] not in _STATUSES:
        raise ValueError(f"mcp_index: record {rec['id']} bad status {rec['status']!r}")
    if not isinstance(rec["aliases"], list) or not isinstance(rec["keywords"], list):
        raise ValueError(f"mcp_index: record {rec['id']} aliases/keywords must be lists")
    if not rec["url"]:
        raise ValueError(f"mcp_index: record {rec['id']} has empty url")
    try:
        if int(rec["ttl_days"]) <= 0:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError(f"mcp_index: record {rec['id']} ttl_days must be a positive int") from exc


def list_records() -> list[JsonDict]:
    """All records (deep copies — callers may not mutate the zone)."""
    return [dict(r) for r in load_index()["records"]]


# -------------------------------------------------------------- resolution ----
def normalize(query: str) -> str:
    """Lowercase, strip accents-free non-alphanumerics, collapse whitespace."""
    return _NON_ALNUM.sub(" ", query.lower()).strip()


def _tokens(query: str) -> set[str]:
    return {t for t in normalize(query).split() if t}


def _alias_tokens(rec: JsonDict) -> set[str]:
    toks = set(_tokens(rec["capability"]))
    for a in rec["aliases"]:
        toks |= _tokens(a)
    return toks


def _match_tier(rec: JsonDict, query: str) -> tuple[int, int]:
    """(tier, score) for this record against the normalized query; (9, 0) = none."""
    q = normalize(query)
    if not q:
        return (9, 0)
    names = [rec["id"], *rec["aliases"], rec["capability"]]
    names_n = [normalize(n) for n in names]
    # tier 1: exact
    if q in names_n:
        return (1, 100)
    # tier 2: token/prefix (both directions, guard trivial prefixes)
    if len(q) >= 3:
        for n in names_n:
            if n and (n.startswith(q) or q.startswith(n)):
                return (2, 50)
    # tier 3: keyword overlap (query tokens vs keywords + alias tokens)
    qt = _tokens(query)
    rt = set(rec["keywords"]) | _alias_tokens(rec)
    overlap = len(qt & rt)
    if overlap:
        return (3, overlap)
    return (9, 0)


def resolve(query: str) -> JsonDict | None:
    """Best record for a capability query, or None (deterministic)."""
    ranked = search(query)
    return ranked[0] if ranked else None


def search(query: str) -> list[JsonDict]:
    """All matching records, ranked (tier, -score, id) — deterministic."""
    hits: list[tuple[int, int, str, JsonDict]] = []
    for rec in list_records():
        tier, score = _match_tier(rec, query)
        if tier < 9:
            hits.append((tier, -score, rec["id"], rec))
    hits.sort(key=lambda h: (h[0], h[1], h[2]))
    return [h[3] for h in hits]


def redirect_target(rec: JsonDict, query: str) -> str:
    """The link a resolving redirect should carry.

    Registry fallbacks substitute the ORIGINAL query into their `{query}`
    placeholder (URL-encoded — the value lands in a Location header);
    everything else redirects to the record's url.
    """
    tpl = rec.get("redirect") or rec["url"]
    return tpl.replace("{query}", quote_plus(query.strip()))


def public_face(rec: JsonDict) -> JsonDict:
    """The wire-safe subset for /mcp/resolve and /mcp/<capability> JSON."""
    return {
        "id": rec["id"],
        "kind": rec["kind"],
        "url": rec["url"],
        "redirect": rec.get("redirect"),
        "capability": rec["capability"],
        "summary": rec["summary"],
        "verified": rec["status"] == "verified",
        "status": rec["status"],
        "verified_at": rec["verified_at"],
        "ttl_days": rec["ttl_days"],
        "mcp_endpoint": rec.get("mcp_endpoint"),
    }


def registry_fallbacks() -> list[JsonDict]:
    """Registry-search suggestions for queries the zone cannot resolve."""
    out = []
    for rec in list_records():
        if rec.get("redirect"):
            out.append({
                "id": rec["id"],
                "capability": rec["capability"],
                "url": rec["url"],
                "redirect": rec["redirect"],
                "status": rec["status"],
            })
    return out


# ------------------------------------------------------------------- TTL ----
def _verified_date(rec: JsonDict) -> date | None:
    try:
        return date.fromisoformat(str(rec["verified_at"])[:10])
    except ValueError:
        return None


def is_stale(rec: JsonDict, today: date | None = None) -> bool:
    """True once verified_at + ttl_days has passed (or the date is invalid)."""
    d = _verified_date(rec)
    if d is None:
        return True
    ref = today or date.fromtimestamp(time.time())
    return ref > d + timedelta(days=int(rec["ttl_days"]))


def stale_records(refresh: bool = False) -> list[JsonDict]:
    """Records whose verification window has lapsed (zone hygiene)."""
    return [r for r in list_records() if is_stale(r)]


# ---------------------------------------------------- LLM-assisted ranking ----
# Member directive 17:39Z addendum (2): /mcp resolution asks a FREE model lane
# to order the zone's records against the query; deterministic keyword ranking
# stays as the fallback (any lane/parse/timeout failure, or ?mode=keyword).
_LLM_TIMEOUT_S = float(os.environ.get("ESTACION_MCP_LLM_TIMEOUT", "30"))
_LLM_MAX_MATCHES = 5
_LLM_MAX_PROMPT_TOKENS = 600
_LLM_SYSTEM = (
    "You rank MCP capability records for a DNS-style lookup. You receive a "
    "query and a JSON list of records (id, capability, summary, aliases, "
    "keywords). Reply with ONLY a strict JSON array of the most relevant "
    "record ids, best first, maximum 5, no prose, no markdown."
)


def _compact_entries() -> list[JsonDict]:
    """Compact, secret-free record views for the model prompt."""
    return [
        {
            "id": r["id"],
            "capability": r["capability"],
            "summary": r["summary"],
            "aliases": r["aliases"],
            "keywords": r["keywords"],
        }
        for r in list_records()
    ]


def _call_model(query: str) -> str:
    """Ask the free lanes (pollinations -> opencode-free; never paid) to rank.

    Calls estacion.backends.chat_completion through the MODULE so hermetic
    stubs (which replace the module attribute) intercept it. Any lane/timeout
    failure raises — the caller falls back to keyword ranking.
    """
    from estacion import backends

    entries = json.dumps(_compact_entries(), ensure_ascii=False)
    user = f"Query: {query}\n\nRecords:\n{entries}\n\nReply with the JSON array of ids now."
    last_exc: Exception | None = None
    for lane in ("pollinations", "opencode-free"):
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(
                backends.chat_completion, lane, lane, user,
                _LLM_MAX_PROMPT_TOKENS, _LLM_SYSTEM,
            )
            return future.result(timeout=_LLM_TIMEOUT_S)
        except Exception as exc:  # BackendError, timeout, anything lane-ish
            last_exc = exc
            continue
        finally:
            pool.shutdown(wait=False)  # never block the route past its cap
    raise RuntimeError(f"all free lanes failed for mcp llm rank: {last_exc}")


def _parse_id_array(text: str) -> list[str]:
    """Strict parse: the first JSON array of strings in the reply."""
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("no JSON array in model reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise ValueError("model reply is not an array of strings")
    return data


def llm_rank(query: str) -> list[JsonDict] | None:
    """Ordered records per the model's relevance judgement, or None on any
    failure (lane error, timeout, unparseable reply, unknown ids)."""
    try:
        raw = _call_model(query)
        ids = _parse_id_array(raw)
    except Exception as exc:
        logger.info("mcp_index: llm rank failed, using keyword fallback: %s", exc)
        return None
    by_id = {r["id"]: r for r in list_records()}
    out: list[JsonDict] = []
    for rid in ids[:_LLM_MAX_MATCHES]:
        rec = by_id.get(rid)
        if rec is not None and all(rec["id"] != r["id"] for r in out):
            out.append(dict(rec))
    return out or None


def ranked_matches(query: str, mode: str | None = None) -> tuple[list[JsonDict], str]:
    """Best-effort ordered matches: LLM ranking, keyword fallback.

    Returns ``(records, resolver)`` with resolver in {"llm", "keyword"}.
    ``mode="keyword"`` (e.g. ?mode=keyword) forces the deterministic path.
    """
    if mode != "keyword":
        llm = llm_rank(query)
        if llm:
            return llm, "llm"
    return search(query), "keyword"


"""R1590 Phase 3: Cost-adaptive routing — prefer backends with better recent accuracy.

Onion pattern: falls back to static preferences when insufficient feedback data
(< 10 records). Only deviates from base order when evidence supports it.

Used by estacion/router.py _select_backend() to dynamicize routing.
"""

from __future__ import annotations

import json
import logging
from typing import Final

from estacion.paths import data_dir
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

_FEEDBACK_DIR = data_dir() / "estacion_feedback"
_MIN_SAMPLES = 10  # minimum records before deviating from base order
# Lanes that cannot fail by construction (the offline lane returns a canned
# honest reply in ~0ms and is always logged success:true). Raw success-rate
# scoring therefore crowns them over live lanes after any history accumulates
# — observed 2026-12-26: the port routed factual straight to local because the
# canned lane held a perfect 100 score. They are last-resort lanes by design
# (BACKEND_PREFERENCES lists local last everywhere): rank live lanes
# adaptively, pin fallback-only lanes at the tail.
_FALLBACK_ONLY: Final[frozenset[str]] = frozenset({"local"})


def _read_feedback_records() -> list[JsonDict]:
    """Read all feedback records from the feedback directory. Best-effort."""
    if not _FEEDBACK_DIR.is_dir():
        return []
    records: list[JsonDict] = []
    for jsonl in sorted(_FEEDBACK_DIR.glob("*.jsonl")):
        try:
            for line in jsonl.read_text().strip().split("\n"):
                if line.strip():
                    records.append(json.loads(line))
        except (json.JSONDecodeError, OSError) as exc:
            logger.debug("cost_adaptive: skipping unreadable feedback file %s (best-effort collection): %s", jsonl.name, exc)  # R2125600242 stay
    return records


_EMPTY: Final[str] = ""  # sentinel: name every empty-string mask (T2 long-tail family)


def adaptive_preferences(
    base_prefs: list[str],
    query_type: str = "",
    exclude: set[str] | None = None,
) -> list[str]:
    """Reorder backend preferences by recent performance.

    Scoring per backend: success_rate * 100 - avg_cost * 1000.
    Requires >= _MIN_SAMPLES feedback records before deviating from base order.
    Falls back to base_prefs when insufficient data (Onion pattern).

    Args:
        base_prefs: Static backend preference order.
        query_type: Filter feedback to this query type, or all if empty.
        exclude: Backend names to exclude from results.

    Returns:
        Reordered backend preference list.
    """
    exclude = exclude or set()
    records = _read_feedback_records()

    if len(records) < _MIN_SAMPLES:
        return [b for b in base_prefs if b not in exclude]

    # Filter by query type if specified
    if query_type:
        records = [r for r in records if r.get("query_type") == query_type]
        if len(records) < _MIN_SAMPLES:
            return [b for b in base_prefs if b not in exclude]

    # Aggregate per-backend stats
    backend_stats: dict[str, JsonDict] = {}
    for r in records:
        backend = r.get("backend", _EMPTY)
        if not backend or backend in exclude:
            continue
        if backend not in backend_stats:
            backend_stats[backend] = {"success": 0, "total": 0, "cost_sum": 0.0, "latency_sum": 0.0}
        stats = backend_stats[backend]
        stats["total"] += 1
        if r.get("success", False):
            stats["success"] += 1
        stats["cost_sum"] += float(r.get("actual_cost_usd", 0) or 0)
        stats["latency_sum"] += float(r.get("latency_ms", 0) or 0)

    # Score each backend: success_rate * 100 - avg_cost * 1000.
    # Fallback-only lanes are never scored (see _FALLBACK_ONLY above).
    scored: list[tuple[str, float]] = []
    for backend, stats in backend_stats.items():
        if stats["total"] < _MIN_SAMPLES:
            continue
        if backend in _FALLBACK_ONLY:
            continue
        success_rate = stats["success"] / max(1, stats["total"])
        avg_cost = stats["cost_sum"] / stats["total"]
        score = success_rate * 100 - avg_cost * 1000
        scored.append((backend, score))

    # Sort by score descending, then merge with base_prefs for backends without data
    scored.sort(key=lambda x: x[1], reverse=True)
    sorted_backends = [b for b, _ in scored]

    # Append live backends from base_prefs that weren't in scored (no feedback
    # data yet) — they still rank above fallback-only lanes.
    for b in base_prefs:
        if b in _FALLBACK_ONLY or b in sorted_backends or b in exclude:
            continue
        sorted_backends.append(b)

    # Fallback-only lanes ride at the tail, in base order (last resort).
    for b in base_prefs:
        if b in _FALLBACK_ONLY and b not in exclude:
            sorted_backends.append(b)
    return sorted_backends

"""Estacion feedback loop — log routing results for cost-adaptive evolution.

After every answered query, the server logs classification accuracy,
actual latency, cost delta, and success/failure. This data feeds back
into cost-adaptive routing (cost_adaptive.py) to reorder backend
preferences by real-world performance.
"""

from __future__ import annotations

from pathlib import Path

import json
import logging
import time
from dataclasses import asdict, dataclass, field

from .shared_types import JsonDict


logger = logging.getLogger(__name__)

from .paths import data_dir

_FEEDBACK_DIR = data_dir() / "estacion_feedback"
_FEEDBACK_FILE = _FEEDBACK_DIR / "feedback.jsonl"


@dataclass
class FeedbackRecord:
    query: str
    query_type: str
    backend: str
    model: str
    estimated_cost_usd: float
    actual_cost_usd: float
    latency_ms: float
    success: bool
    timestamp: float = field(default_factory=time.time)
    # R464726a (RLRF revealed-preference signals): how many fallback hops
    # did this query take before it got an answer (0 = preferred backend
    # served; 1 = single fallback; 2 = emergency sweep). Fallbacks cost
    # money — high weight in the fitness signal.
    fallbacks: int = 0
    # Content hash for repeat-query detection (same hash within a window =
    # the first answer failed to satisfy; customer re-asked). Never store
    # the raw prompt in the fitness path — only the hash, per privacy note.
    query_hash: str = ""

    def to_dict(self) -> JsonDict:
        """Return a JSON-shaped feedback record payload."""
        return asdict(self)

    def fitness_score(self) -> float:
        """0.0-1.0 quality signal for evolution.

        Combines success (binary), cost accuracy, latency, and fallback
        penalty. High score = successful, cheap, fast, no fallback.
        """
        if not self.success:
            return 0.0
        cost_accuracy = 1.0
        if self.estimated_cost_usd > 0:
            ratio = self.actual_cost_usd / self.estimated_cost_usd
            cost_accuracy = max(0.0, 1.0 - abs(ratio - 1.0))
        latency_score = 1.0
        if self.latency_ms > 0:
            latency_score = max(0.0, 1.0 - (self.latency_ms / 10000.0))
        fallback_score = max(0.0, 1.0 - 0.4 * self.fallbacks)
        return 0.4 * cost_accuracy + 0.3 * latency_score + 0.2 * fallback_score + 0.1


def log_feedback(record: FeedbackRecord) -> None:
    """Append a feedback record to the JSONL log.

    Creates the feedback directory if it doesn't exist.
    Best-effort — logs warning on failure, never raises.
    """
    try:
        _FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
        with _FEEDBACK_FILE.open("a") as f:
            f.write(json.dumps(record.to_dict()) + "\n")
    except Exception as exc:
        logger.warning("Failed to log Estacion feedback: %s", exc)


def _load_records(backend: str | None = None, limit: int = 1000) -> list[FeedbackRecord]:
    """Load recent feedback records from JSONL, newest last.

    Filters by backend if provided. Returns up to `limit` records.
    Returns empty list on any error (Onion fallback).
    """
    if not _FEEDBACK_FILE.exists():
        return []
    try:
        records: list[FeedbackRecord] = []
        with _FEEDBACK_FILE.open("r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    if not isinstance(d, dict):
                        continue
                    rec = FeedbackRecord(**{k: d[k] for k in FeedbackRecord.__dataclass_fields__ if k in d})
                    if backend is None or rec.backend == backend:
                        records.append(rec)
                except (json.JSONDecodeError, TypeError):
                    continue
        return records[-limit:]
    except Exception as exc:
        logger.warning("Failed to load Estacion feedback: %s", exc)
        return []


def recent_accuracy(backend: str, window: int = 100) -> float:
    """Rolling success rate for a backend.

    Returns 0.5 (neutral) when insufficient data (< 5 records).
    This prevents new backends from being penalized before they've
    had a chance to prove themselves.
    """
    records = _load_records(backend=backend, limit=window)
    if len(records) < 5:
        return 0.5
    successes = sum(1 for r in records if r.success)
    return successes / len(records)


def recent_avg_cost(backend: str, window: int = 100) -> float:
    """Average actual cost for a backend over recent queries.

    Returns 0.0 when no data available (treated as free — Onion
    gives untested backends the benefit of the doubt).
    """
    records = _load_records(backend=backend, limit=window)
    if not records:
        return 0.0
    return sum(r.actual_cost_usd for r in records) / len(records)


def recent_avg_latency_ms(backend: str, window: int = 100) -> float:
    """Average latency in ms for a backend over recent queries.

    Returns 0.0 when no data available.
    """
    records = _load_records(backend=backend, limit=window)
    if not records:
        return 0.0
    return sum(r.latency_ms for r in records) / len(records)

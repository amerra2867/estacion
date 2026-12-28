"""EstacionRouter — ported from upstream estacion/router.py (isomux).

Kept from upstream: the 5-type classification contract, transparent cost
estimates, MARKUP_PCT = 0.20, explain_routing(), RouterResult shape, fallback
sweep. Dropped: MultiAgency provider registry / plan cache / balance watchdog /
runway gating / soma body-context search (flagged in PORT-PLAN.md §e).

Deviation note: upstream `answer()` is async; the port is synchronous because
the ported server is a stdlib http.server with a worker thread.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from estacion.backends import BACKEND_PREFERENCES, COST_PER_1K, chat_completion
from estacion.classifier import QueryClassifier, QueryType
from estacion.feedback import log_feedback
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

# Transparent markup on underlying API cost (upstream R1590).
MARKUP_PCT = 0.20  # 20%


@dataclass
class RouterResult:
    """Result of an Estacion routing decision (upstream shape kept)."""

    query: str = ""
    query_type: QueryType = QueryType.FACTUAL
    reply: str = ""
    backend: str = ""
    model: str = ""
    cost_usd: float = 0.0
    markup_usd: float = 0.0
    total_usd: float = 0.0
    routing_notes: str = ""
    meta: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        """Return the routing result as a JSON-serializable response payload."""
        return {
            "query": self.query,
            "query_type": self.query_type.value,
            "reply": self.reply if self.reply else "",
            "backend": self.backend,
            "model": self.model,
            "cost_usd": round(self.cost_usd, 4),
            "markup_usd": round(self.markup_usd, 4),
            "total_usd": round(self.total_usd, 4),
            "routing_notes": self.routing_notes,
        }


class EstacionRouter:
    """Route queries to backends, track costs, return transparent answers."""

    def __init__(
        self,
        classifier: QueryClassifier | None = None,
        markup_pct: float = MARKUP_PCT,
    ) -> None:
        self.classifier = classifier or QueryClassifier()
        self.markup_pct = markup_pct

    def list_backends(self) -> JsonDict:
        """Available backends with their cost-per-1k (used by GET /models)."""
        return {
            name: {"model": name, "cost_per_1k_usd": cost, "void": "free"}
            for name, cost in COST_PER_1K.items()
        }

    def _select_backend(
        self, qtype: QueryType, exclude: set[str] | None = None
    ) -> tuple[str, str]:
        """Select the best available backend for a query type.

        Phase 2: reorders preferences using cost-adaptive routing when
        sufficient feedback data exists (>= 10 records); static preferences
        otherwise (upstream Onion pattern).
        """
        exclude = exclude or set()
        base_prefs = BACKEND_PREFERENCES.get(qtype.value, BACKEND_PREFERENCES["factual"])
        try:
            from estacion.cost_adaptive import adaptive_preferences

            prefs = adaptive_preferences(base_prefs, query_type=qtype.value, exclude=exclude)
        except Exception as exc:
            logger.debug("cost-adaptive prefs unavailable; static base prefs used: %s", exc)
            prefs = [b for b in base_prefs if b not in exclude]
        for name in prefs:
            if name in exclude:
                continue
            return name, name
        return "local", "local"

    def _estimate_cost(self, backend: str, tokens: int = 1000) -> float:
        """Cost estimate for a backend call (transparent, shown to the visitor)."""
        return COST_PER_1K.get(backend, 0.0) * (tokens / 1000.0)

    def answer(self, query: str, timeout: float = 30.0) -> RouterResult:
        """Classify, route, answer with fallbacks, and log fitness feedback."""
        t0 = time.monotonic()
        qtype, scores = self.classifier.classify_with_score(query)
        backend, model = self._select_backend(qtype)
        cost = self._estimate_cost(backend, tokens=max(1, len(query) // 4))
        markup = cost * self.markup_pct
        total = cost + markup
        notes = f"Routed {qtype.value} -> {backend}/{model}."
        fallbacks = 0
        reply = ""
        try:
            reply = chat_completion(backend, model, query, max_tokens=800)
        except Exception as exc:
            notes += f" Primary failed: {exc}."
            for pref in BACKEND_PREFERENCES.get(qtype.value, BACKEND_PREFERENCES["factual"]):
                if pref == backend:
                    continue
                try:
                    reply = chat_completion(pref, pref, query, max_tokens=800)
                    backend, model = pref, pref
                    markup = cost * self.markup_pct
                    total = cost + markup
                    fallbacks += 1
                    notes += f" Fallback to {pref} succeeded."
                    break
                except Exception as exc2:
                    notes += f" Fallback {pref} also failed: {exc2}."
            if not reply:
                notes += " All lanes failed; returning the honest offline reply."
                reply = (
                    "[estacion offline] No backend lane answered. Query logged, "
                    "no reply fabricated."
                )
                backend, model = "local", "local"

        latency_ms = (time.monotonic() - t0) * 1000
        result = RouterResult(
            query=query,
            query_type=qtype,
            reply=reply,
            backend=backend,
            model=model,
            cost_usd=cost,
            markup_usd=markup,
            total_usd=total,
            routing_notes=notes,
            meta={"latency_ms": round(latency_ms, 1), "fallbacks": fallbacks},
        )
        try:
            log_feedback(
                _FeedbackRecordShim(
                    query=query,
                    query_type=qtype.value,
                    backend=backend,
                    model=model,
                    estimated_cost_usd=cost,
                    actual_cost_usd=cost,
                    latency_ms=latency_ms,
                    # A canned offline-lane reply is not a successful answer:
                    # logging it as success=0ms/$0 crowned "local" in the
                    # adaptive ranking (poisoned feedback, 2026-12-26).
                    success=bool(reply) and backend != "local",
                    fallbacks=fallbacks,
                )
            )
        except Exception as exc:
            logger.warning("fitness feedback logging failed (best-effort): %s", exc)
        return result

    def explain_routing(self, query: str) -> JsonDict:
        """Explain how a query would be routed without calling backends."""
        qtype, scores = self.classifier.classify_with_score(query)
        backend, model = self._select_backend(qtype)
        cost = self._estimate_cost(backend)
        markup = cost * self.markup_pct
        return {
            "query": query,
            "classified_type": qtype.value,
            "type_scores": {k.value: v for k, v in scores.items()},
            "selected_backend": backend,
            "selected_model": model,
            "estimated_cost_usd": round(cost, 4),
            "markup_usd": round(markup, 4),
            "total_usd": round(cost + markup, 4),
            "all_backends_for_type": BACKEND_PREFERENCES.get(
                qtype.value, BACKEND_PREFERENCES["factual"]
            ),
        }

def _FeedbackRecordShim(**kwargs: Any) -> Any:
    """Build the upstream FeedbackRecord shape without importing it eagerly."""
    from estacion.feedback import FeedbackRecord

    return FeedbackRecord(**kwargs)

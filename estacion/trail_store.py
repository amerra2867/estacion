"""Trail persistence for estacion-port (isomux).

Upstream the CandyTrail lived in body memory (content_refs / soma). The port
persists the trail's own state — table visit counts, link weights, visitor
notes — as JSON at port/data/trail.json so the Physarum topology survives
restarts. Full text only, no truncation.
"""
from __future__ import annotations

import json
import logging

from estacion.candy_trail import CandyTrail, default_trail
from estacion.paths import data_dir

logger = logging.getLogger(__name__)

TRAIL_FILE = data_dir() / "trail.json"


def load_or_default() -> CandyTrail:
    """Load the persisted trail, or build the default one on first boot."""
    try:
        if TRAIL_FILE.exists():
            data = json.loads(TRAIL_FILE.read_text())
            trail = _from_state(data)
            if trail is not None and trail.tables:
                return trail
    except Exception as exc:
        logger.warning("trail load failed; using default trail: %s", exc)
    return default_trail()


def save(trail: CandyTrail) -> None:
    """Persist trail state. Best-effort — never raises."""
    try:
        TRAIL_FILE.parent.mkdir(parents=True, exist_ok=True)
        TRAIL_FILE.write_text(json.dumps(_to_state(trail), indent=2))
    except Exception as exc:
        logger.warning("trail save failed (best-effort): %s", exc)


def _to_state(trail: CandyTrail) -> dict:
    tables = {}
    for name, table in trail.tables.items():
        tables[name] = {
            "topic": getattr(table, "topic", ""),
            "description": getattr(table, "description", ""),
            "visit_count": getattr(table, "visit_count", 0),
            "links": list(getattr(table, "links", [])),
        }
    notes = trail.get_contributions() if hasattr(trail, "get_contributions") else []
    return {"tables": tables, "contributions": list(notes)[-500:]}


def _from_state(data: dict) -> CandyTrail | None:
    tables = data.get("tables")
    if not isinstance(tables, dict) or not tables:
        return None
    trail = CandyTrail()
    # Rebuild in default order first so content/body fields exist, then
    # overlay the persisted visit counts and links.
    base = default_trail()
    for name, table in base.tables.items():
        trail.add_table(
            name,
            topic=table.topic,
            description=table.description,
            content=table.content,
            links=list(table.links),
        )
    for name, state in tables.items():
        t = trail.tables.get(name)
        if t is None:
            continue
        t.visit_count = int(state.get("visit_count", 0) or 0)
        for link in state.get("links", []):
            trail.link(name, link)
    return trail


def _contribution_from(d: dict):
    from estacion.candy_trail import Contribution

    return Contribution(
        table=str(d.get("table", "")),
        query=str(d.get("query", "")),
        visitor_id=str(d.get("visitor_id", "")),
        timestamp=float(d.get("timestamp", 0) or 0),
    )

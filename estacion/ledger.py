"""Local cost ledger for estacion-port (isomux).

Upstream this was multiaim_agents.economics.models.CostEntry +
economics.runway.record_cost, persisted into the body's economics.db.
The office has no body economics DB; the port keeps the same entry shape
and appends to port/data/costs.jsonl. Never truncates (wound class R5761/R5861).
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .shared_types import JsonDict

logger = logging.getLogger(__name__)

from .paths import data_dir

DATA_DIR = data_dir()
LEDGER_FILE = DATA_DIR / "costs.jsonl"


@dataclass
class CostEntry:
    """One cost/revenue event. Shape mirrors upstream economics.models.CostEntry."""

    provider: str = ""
    amount_usd: float = 0.0
    category: str = "cost"  # "cost" | "revenue"
    notes: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


def record_cost(entry: CostEntry) -> None:
    """Append a cost entry to the JSONL ledger. Raises on failure (caller logs)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with LEDGER_FILE.open("a") as f:
        f.write(json.dumps(entry.__dict__, sort_keys=True) + "\n")

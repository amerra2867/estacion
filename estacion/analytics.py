"""Shared Estacion analytics sinks — ported (isomux).

Upstream wrote to the body's soma.db. The port writes to port/data/estacion.db
(SQLite) with the same columns PLUS a `source` column (self|external) so the
self-query-vs-real-work split (addendum §5: ~84% of finds-work rows were the
probe's own tuples) is visible instead of buried.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

from .paths import data_dir

_DATA_DIR = data_dir()
_DB_FILE = _DATA_DIR / "estacion.db"


def log_query(query: str, backend: str, paid: bool, source: str = "external") -> None:
    """Write one Estacion query record. Full text, never truncated (R473787)."""
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(_DB_FILE, timeout=5)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS estacion_queries ("
                "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
                "  query TEXT NOT NULL,"
                "  backend TEXT DEFAULT '',"
                "  paid INTEGER DEFAULT 0,"
                "  source TEXT DEFAULT 'external',"
                "  created_at TEXT NOT NULL"
                ")"
            )
            conn.execute(
                "INSERT INTO estacion_queries (query, backend, paid, source, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (query, backend, int(paid), source, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("estacion query log failed: %s", exc)


def mark_backend(query: str, backend: str) -> None:
    """Backfill the backend on the newest ticket-path intake row for a query.

    The ticket door logs at intake (so provenance is durable before the
    model call), which leaves backend empty; the answer worker calls this
    once router.answer returns.
    """
    try:
        conn = sqlite3.connect(_DB_FILE, timeout=5)
        try:
            conn.execute(
                "UPDATE estacion_queries SET backend=? WHERE id = ("
                "  SELECT id FROM estacion_queries"
                "  WHERE query=? AND backend=''"
                "  ORDER BY id DESC LIMIT 1)",
                (backend, query),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("estacion backend backfill failed: %s", exc)


def query_counts() -> dict[str, int]:
    """Durable query counters for /stats (process counters reset on restart)."""
    try:
        conn = sqlite3.connect(_DB_FILE, timeout=5)
        try:
            row = conn.execute("SELECT COUNT(*) FROM estacion_queries").fetchone()
            self_row = conn.execute(
                "SELECT COUNT(*) FROM estacion_queries WHERE source='self'"
            ).fetchone()
        finally:
            conn.close()
        return {
            "queries_total_durable": int(row[0]) if row else 0,
            "queries_self_durable": int(self_row[0]) if self_row else 0,
        }
    except Exception:
        return {"queries_total_durable": 0, "queries_self_durable": 0}

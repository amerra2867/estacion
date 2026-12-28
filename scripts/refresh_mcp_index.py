#!/usr/bin/env python3
"""Refresh the MCP capability zone from public sources (member directive 17:39Z).

Stdlib only. Scans the official modelcontextprotocol/servers contents API plus
public registry endpoints (best-effort, honest per-source failures), merges
into the zone (dedupe by id/URL, never invents, keeps unverified when a source
is unavailable), and writes atomically. A source failing NEVER fails the run —
the summary reports it.

Usage:
  python3 scripts/refresh_mcp_index.py --index estacion/data/mcp_index.json [--dry-run]
                                        [--source modelcontextprotocol-reference]...
                                        [--max-entries 25]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from estacion import mcp_index_sync as sync  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the MCP capability zone from public sources")
    parser.add_argument("--index", default="estacion/data/mcp_index.json",
                        help="zone file to refresh (default: the packaged asset path in a checkout)")
    parser.add_argument("--dry-run", action="store_true", help="report the merge without writing")
    parser.add_argument("--source", action="append", default=None,
                        help="only run these source ids (repeatable)")
    parser.add_argument("--max-entries", type=int, default=sync.MAX_PER_SOURCE,
                        help="per-source entry cap")
    args = parser.parse_args()

    zone_path = Path(args.index)
    try:
        zone = json.loads(zone_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"FAIL: cannot read zone {zone_path}: {exc}", file=sys.stderr)
        return 1

    sources = sync.SOURCES
    if args.source:
        wanted = set(args.source)
        sources = [s for s in sources if s["id"] in wanted]
        missing = wanted - {s["id"] for s in sources}
        if missing:
            print(f"note: unknown source ids ignored: {sorted(missing)}")

    result = sync.run_sync(zone, sources=sources)

    for rep in result["reports"]:
        if rep["status"] == "ok":
            print(f"source {rep['source']}: ok, {len(rep.get('records', []))} entries fetched")
        else:
            print(f"source {rep['source']}: UNAVAILABLE ({rep.get('detail', 'no detail')}) — kept zone records as-is")
    change = result["change"]
    print(f"merge: added={change['added']} updated={change['updated']} total={change['total']}")

    if args.dry_run:
        print("dry-run: zone NOT written")
        return 0
    try:
        sync.atomic_write_index(zone_path, zone)
    except Exception as exc:
        print(f"FAIL: atomic write failed: {exc}", file=sys.stderr)
        return 1
    print(f"zone written: {zone_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

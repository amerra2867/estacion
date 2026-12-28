#!/usr/bin/env python3
"""Self-query probe — ported (isomux).

Upstream: tasks.estacion_self_query cron (R468351) moved the duck-demo
finds-work gate by issuing canonical probe tuples. The port keeps the probe
but marks it source=self so /stats can report self vs external separately —
the addendum's honest question ("is self-query work?") stays visible instead
of buried.

Runs with NO office bearer: plain HTTP to the bar + file drops only.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request


def probe(base_url: str, timeout: float = 200.0) -> dict:
    """One canonical probe: /health + one self-marked query."""
    results: dict = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": False}
    base = base_url.rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=10) as resp:
            results["health"] = json.loads(resp.read())
        q = "self-query-probe/explain"
        url = f"{base}/?q={urllib.parse.quote(q)}&mode=json&source=self"
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            results["answer"] = json.loads(resp.read())
        results["ok"] = True
    except Exception as exc:
        results["error"] = str(exc)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Estacion self-query probe (source=self)")
    parser.add_argument("--base", default="http://127.0.0.1:8186")
    parser.add_argument("--out", default="", help="optional file drop for the probe record")
    parser.add_argument("--quiet", action="store_true",
                        help="exit 0 silently on success (command schedules message nobody)")
    args = parser.parse_args()
    record = probe(args.base)
    line = json.dumps(record)
    if args.out:
        with open(args.out, "a") as f:
            f.write(line + "\n")
    if record["ok"] and args.quiet:
        return 0  # exit 0, print nothing: the schedule messages nobody
    print(line[:600])
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

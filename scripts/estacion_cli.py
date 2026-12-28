#!/usr/bin/env python3
"""Estacion CLI — ported (isomux).

Upstream wrapped body modules; the port wraps estacion-port directly.
Explain and benchmark are offline (no backend call); answer routes for real.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from estacion import EstacionRouter  # noqa: E402


def cmd_explain(args: argparse.Namespace) -> int:
    router = EstacionRouter()
    expl = router.explain_routing(args.query)
    print(json.dumps(expl, indent=2))
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    router = EstacionRouter()
    result = router.answer(args.query)
    print(f"Query:    {result.query}")
    print(f"Type:     {result.query_type.value}")
    print(f"Backend:  {result.backend} / {result.model}")
    print(
        f"Cost:     ${result.cost_usd:.4f} + ${result.markup_usd:.4f} markup"
        f" = ${result.total_usd:.4f}"
    )
    print(f"Notes:    {result.routing_notes}")
    print(f"Reply:\n{result.reply}")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    router = EstacionRouter()
    queries = args.queries
    if Path(queries).exists():
        lines = Path(queries).read_text().splitlines()
    else:
        lines = queries.split("|")
    results: list[dict[str, Any]] = []
    for q in lines:
        q = q.strip()
        if not q:
            continue
        expl = router.explain_routing(q)
        results.append({"query": q, **expl})
    print(json.dumps(results, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Estacion CLI (estacion-port)")
    sub = parser.add_subparsers(dest="command", required=True)
    explain_p = sub.add_parser("explain", help="Show routing decision")
    explain_p.add_argument("query", help="Query string")
    explain_p.set_defaults(func=cmd_explain)
    answer_p = sub.add_parser("answer", help="Route and answer")
    answer_p.add_argument("query", help="Query string")
    answer_p.set_defaults(func=cmd_answer)
    bench_p = sub.add_parser("benchmark", help="Batch routing analysis")
    bench_p.add_argument("queries", help="Query string or file")
    bench_p.set_defaults(func=cmd_benchmark)
    args = parser.parse_args()
    func: Any = args.func
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())

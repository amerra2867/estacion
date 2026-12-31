#!/usr/bin/env python3
"""Task-board sync — the office-board link (read-only consumer).

My pick per PORT-PLAN Q2: the bar CONSUMES the board; posting board tasks
from an unauthenticated bar process would be the wrong posture, so the poster
direction stays with agent turns.

Flow: an agent turn (which holds the office bearer + turn header) runs this
script; it GETs the office task board and writes a trimmed read-only drop to
port/data/board.json. The bar serves it at GET /board. The bar itself never
calls the office API.

Usage (from an agent turn):
  ISOMUX_TURN=<current turn> python3 scripts/taskboard_sync.py
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path

# Optional office integration: the Isomux authority socket path is required
# from the environment (no office-local default).
SOCKET = os.environ.get("ISOMUX_SOCKET", "")


def default_data_dir() -> Path:
    """State dir: ESTACION_DATA_DIR override, else repo-relative data/."""
    env = os.environ.get("ESTACION_DATA_DIR")
    return Path(env) if env else Path(__file__).resolve().parent.parent / "data"


def fetch_tasks(turn: str, status: str = "all") -> dict:
    """GET /api/tasks through the office authority socket."""
    req = (
        f"GET /api/tasks?status={status} HTTP/1.1\r\n"
        f"Host: isomux\r\n"
        f"X-Isomux-Turn: {turn}\r\n"
        f"Connection: close\r\n\r\n"
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(SOCKET)
        s.sendall(req.encode())
        chunks = []
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    status_line = head.split(b"\r\n", 1)[0].decode()
    code = int(status_line.split()[1])
    if code != 200:
        raise RuntimeError(f"office API returned {status_line}")
    return json.loads(body.decode("utf-8", "replace"))


def trim(tasks: dict) -> dict:
    """Read-only, trimmed view for the bar's /board surface."""
    items = tasks if isinstance(tasks, list) else tasks.get("tasks", [])
    out = []
    for t in items:
        if not isinstance(t, dict):
            continue
        out.append({
            "id": t.get("id"),
            "title": str(t.get("title", ""))[:200],
            "priority": t.get("priority"),
            "status": t.get("status"),
            "assignee": t.get("assignee"),
            "roomId": t.get("roomId"),
            "updatedAt": t.get("updatedAt") or t.get("updated_at"),
        })
    return {
        "source": "office task board (read-only drop)",
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "count": len(out),
        "tasks": out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync the office task board into the bar's drop file")
    parser.add_argument("--turn", default=os.environ.get("ISOMUX_TURN", ""),
                        help="the live X-Isomux-Turn value (agent turns hold one)")
    parser.add_argument("--out", default=str(default_data_dir() / "board.json"))
    parser.add_argument("--status", default="all")
    args = parser.parse_args()
    if not SOCKET:
        print("ISOMUX_SOCKET is required (path to the Isomux authority socket)", file=sys.stderr)
        return 1
    if not args.turn:
        print("no turn handle available; run from an agent turn with ISOMUX_TURN set", file=sys.stderr)
        return 1
    data = fetch_tasks(args.turn, args.status)
    trimmed = trim(data)
    Path(args.out).write_text(json.dumps(trimmed, indent=2))
    print(f"board drop written: {args.out} ({trimmed['count']} tasks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

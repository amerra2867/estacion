#!/usr/bin/env python3
"""#lobby relay consumer — drains the bar's local outbox into the room chat.

The BAR never sends anything outside this box (lobby_bridge is file-drop only
and disabled by default). This script runs from an AGENT turn — which holds
the office bearer — and posts drained events to the room chat. Rowan's
explicit word is required to flip the config's enabled flag before any of
this does anything.

Usage (from an agent turn):
  ISOMUX_TURN=<turn> python3 scripts/lobby_relay_post.py --room <roomId> [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from estacion import lobby_bridge  # noqa: E402

# Optional office integration: the Isomux authority socket path is required
# from the environment (no office-local default).
SOCKET = os.environ.get("ISOMUX_SOCKET", "")


def post_to_room(room_id: str, turn: str, text: str) -> int:
    body = json.dumps({"text": text[:4000]}).encode()
    req = (
        f"POST /api/rooms/{room_id}/chat HTTP/1.1\r\n"
        f"Host: isomux\r\n"
        f"X-Isomux-Turn: {turn}\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode() + body
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(SOCKET)
        s.sendall(req)
        chunks = []
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    raw = b"".join(chunks)
    status = int(raw.split(b"\r\n", 1)[0].split()[1])
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description="Drain bar events to #lobby (room chat)")
    parser.add_argument("--room", default=os.environ.get("ESTACION_LOBBY_ROOM", ""))
    parser.add_argument("--turn", default=os.environ.get("ISOMUX_TURN", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not lobby_bridge.outbox_enabled():
        print("lobby relay disabled (config enabled=false); nothing to do")
        return 0
    if args.dry_run or not args.room or not args.turn:
        events = lobby_bridge.peek()
        if not events:
            print("outbox empty")
            return 0
        print(json.dumps(events, indent=2)[:3000])
        print(f"({len(events)} events; dry-run/missing args: outbox left intact)")
        return 0
    if not SOCKET:
        print("ISOMUX_SOCKET is required (path to the Isomux authority socket)", file=sys.stderr)
        return 1
    events = lobby_bridge.drain()
    if not events:
        print("outbox empty")
        return 0
    for ev in events:
        text = f"[bar] {ev['event']}: {ev['detail']}"
        status = post_to_room(args.room, args.turn, text)
        print(f"posted ({status}): {text[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

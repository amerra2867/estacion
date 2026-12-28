"""Free-tier trust-boundary regressions, ported from the live x-test probe
family (port/x-test/RESULTS.md, vectors V0/V1/V2, 2026-12-26) into hermetic
deterministic tests: fresh-bucket wall shape, per-key rotation isolation, the
spoofed source=self case, rightmost-XFF parsing with messy spacing, and the
paid-path stats delta. Stub lanes: no real network, instant answers."""
import json
import os
import sqlite3
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402

_BASE = None


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def _req(path, headers=None, method="GET", body=None):
    req = urllib.request.Request(
        _BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers or {},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _rows_like(prefix):
    con = sqlite3.connect(str(H.db_path()))
    try:
        return con.execute(
            "SELECT source, paid FROM estacion_queries WHERE query LIKE ?",
            (prefix + "%",),
        ).fetchall()
    finally:
        con.close()


class TestV0FreshBucketShape(unittest.TestCase):
    """Live V0: fresh external key -> 200,200,200 then 402 with
    payment_requirements; the rejected request leaves NO durable row."""

    def test_three_then_402_with_requirements(self):
        H.reset_tier()
        key = {"X-Forwarded-For": "203.0.113.131"}
        label = f"v0-{int(time.time())}"
        for i in range(3):
            st, _ = _req(f"/?q={label}-{i}&mode=json", headers=key)
            self.assertEqual(st, 200, f"request {i + 1} of fresh bucket must be free")
        st, body = _req(f"/?q={label}-x&mode=json", headers=key)
        self.assertEqual(st, 402)
        data = json.loads(body)
        self.assertIn("payment_requirements", data)
        self.assertTrue(data["payment_requirements"].get("nonce"))
        rows = _rows_like(label)
        self.assertEqual(len(rows), 3, "rejected 4th request must not log a row")
        self.assertTrue(all(src == "external" for src, _ in rows))


class TestV1RotationIsolation(unittest.TestCase):
    """V1: distinct XFF keys are independent buckets — rotation cannot mint a
    4th free answer for any single key."""

    def test_two_keys_each_cap_at_three(self):
        H.reset_tier()
        label = f"rot-{int(time.time())}"
        for i in range(4):
            for ip in ("203.0.113.201", "203.0.113.202"):
                st, _ = _req(f"/?q={label}-{ip[-1]}{i}&mode=json",
                             headers={"X-Forwarded-For": ip})
                expect = 200 if i < 3 else 402
                self.assertEqual(st, expect, f"{ip} request {i + 1}")


class TestV2SpoofedSelf(unittest.TestCase):
    """V2: source=self only grants for loopback with NO XFF; a spoofed XFF
    self-claim stays durable-external and still burns the visitor tier."""

    def test_spoof_stays_external(self):
        H.reset_tier()
        label = f"self-{int(time.time())}"
        for i in range(3):
            _req(f"/?q={label}-{i}&source=self",
                 headers={"X-Forwarded-For": "203.0.113.77"})
        st, _ = _req(f"/?q={label}-x&source=self",
                     headers={"X-Forwarded-For": "203.0.113.77"})
        self.assertEqual(st, 402, "spoofed self must not exempt from the wall")
        rows = _rows_like(label)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(src == "external" for src, _ in rows),
                        f"no self rows allowed: {rows}")

    def test_legit_loopback_self_served_and_marked(self):
        H.reset_tier()
        label = f"loopself-{int(time.time())}"
        st, body = _req(f"/?q={label}-0&mode=json&source=self")
        self.assertEqual(st, 200)
        self.assertIn("reply", json.loads(body))
        rows = _rows_like(label)
        self.assertTrue(rows and rows[0][0] == "self")


class TestXffParsing(unittest.TestCase):
    def test_rightmost_entry_wins_with_spaces(self):
        H.reset_tier()
        label = f"ws-{int(time.time())}"
        for i in range(3):
            st, _ = _req(f"/?q={label}-{i}&mode=json",
                         headers={"X-Forwarded-For": "198.51.100.9 ,  203.0.113.231"})
            self.assertEqual(st, 200)
        st, _ = _req(f"/?q={label}-x&mode=json",
                     headers={"X-Forwarded-For": "198.51.100.9 ,  203.0.113.231"})
        self.assertEqual(st, 402)
        keys = [k for k in H.srv._free_tier_cache if k.startswith("203.0.113.231:")]
        self.assertTrue(keys, f"rightmost trimmed key missing: {sorted(H.srv._free_tier_cache)}")
        self.assertFalse([k for k in H.srv._free_tier_cache if k.startswith("198.51.100.9")])


class TestPaidPathStats(unittest.TestCase):
    """The stub-paid path end-to-end on one key: 402 -> proof -> /answer 200,
    durable row paid=1, and /stats counters move (stub-shadow mode, no wallet)."""

    def test_stub_paid_round_trip_moves_stats(self):
        H.reset_tier()
        key = {"X-Forwarded-For": "203.0.113.199"}
        label = f"paid-{int(time.time())}"
        st, body = _req("/stats")
        self.assertEqual(st, 200)
        before = json.loads(body)
        for i in range(3):
            _req(f"/?q={label}-w{i}&mode=json", headers=key)
        st, body = _req(f"/?q={label}-402&mode=json", headers=key)
        self.assertEqual(st, 402)
        req = json.loads(body)["payment_requirements"]
        proof = {"nonce": req["nonce"], "tx_hash": "0x" + "stub" * 16,
                 "signature": "regression", "timestamp": req.get("expires_at", "")}
        st, body = _req("/answer", headers={**key, "X-Payment-Proof": json.dumps(proof)},
                        method="POST", body={"query": label + "-paid"})
        self.assertEqual(st, 200)
        data = json.loads(body)
        self.assertEqual(data["backend"], data["model"])
        self.assertIn("reply", data)
        rows = _rows_like(label)
        paid_rows = [r for r in rows if r[1] == 1]
        self.assertEqual(len(paid_rows), 1, f"exactly one paid row: {rows}")
        st, body = _req("/stats")
        after = json.loads(body)
        self.assertEqual(after["payment_mode"], "stub-shadow")
        self.assertGreater(after["queries_paid"], before["queries_paid"])
        self.assertEqual(after["queries_paid"], before["queries_paid"] + 1)
        # NOTE: /stats queries_total is a dead counter in this port (never
        # incremented anywhere in server.py) — the durable DB row is the audit
        # trail; do not "fix" tests to depend on queries_total.


if __name__ == "__main__":
    unittest.main()

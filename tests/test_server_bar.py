"""Server tests: health string, two-hop ticket contract, honest manifest,
query-length cap, stats durable counters (ported + new audit-fix regressions)."""
import hashlib
import json
import os
import sys
import threading
import time
import unittest
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import estacion.server as srv  # noqa: E402
from estacion.server import LLMS_TXT, MAX_QUERY_LENGTH, run_server  # noqa: E402

_PORT = int(os.environ.get("ESTACION_TEST_PORT", "18186"))  # overridable: concurrent sessions must not fight over the harness port
_BASE = f"http://127.0.0.1:{_PORT}"


server = None


def setUpModule():
    global server
    server = run_server(_PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.4)


def tearDownModule():
    # Free the harness port so later modules in a discover run can bind it.
    if server is not None:
        server.shutdown()
        server.server_close()


def _reset_free_tier():
    """Test isolation: the free tier is 3/day per IP and every test shares one."""
    srv._free_tier_cache.clear()


def _get(path, headers=None, timeout=20):
    req = urllib.request.Request(_BASE + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _post(path, payload, headers=None, timeout=60):
    body = json.dumps(payload).encode()
    req = urllib.request.Request(_BASE + path, data=body, headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class TestHealth(unittest.TestCase):
    """Upstream R465775: /health must contain 'estacion' in the body."""

    def test_health_names_service(self):
        status, body = _get("/health")
        self.assertEqual(status, 200)
        self.assertIn("estacion", body)
        self.assertEqual(json.loads(body)["status"], "ok")


class TestTwoHopTicket(unittest.TestCase):
    """Upstream R2125593254/R466248: the HTML page IS the protocol."""

    def setUp(self):
        _reset_free_tier()

    def test_ticket_page_names_bb_url(self):
        status, body = _get("/?q=" + urllib.parse.quote("what is the candy trail"))
        self.assertEqual(status, 200)
        self.assertIn("<html", body.lower())
        self.assertIn("/bb/", body)
        self.assertIn("<a href=", body)

    def test_ticket_page_not_json(self):
        status, body = _get("/?q=" + urllib.parse.quote("what is the candy trail"))
        self.assertNotIn('"reply"', body)

    def test_bb_page_pending_then_answered(self):
        import urllib.parse  # noqa: F401

        status, body = _get("/?q=" + urllib.parse.quote("Reply with one word: cheers"))
        import re

        m = re.search(r'/bb/([a-f0-9]+)', body)
        self.assertIsNotNone(m)
        ticket_id = m.group(1)
        # pending page exists immediately
        status, body = _get(f"/bb/{ticket_id}")
        self.assertEqual(status, 200)
        self.assertIn('<div class="assistant">', body)
        # wait for the worker (offline lane fallback keeps this fast/deterministic)
        deadline = time.time() + 240
        answered = False
        while time.time() < deadline:
            _, body = _get(f"/bb/{ticket_id}")
            reply = body.split('<div class="assistant">', 1)[1].split("</div>", 1)[0]
            if reply.strip():
                answered = True
                break
            time.sleep(3)
        self.assertTrue(answered, "ticket was never answered by the worker")

    def test_json_face_opt_in(self):
        status, body = _get(
            "/?q=" + urllib.parse.quote("Reply with one word: cheers") + "&mode=json",
            timeout=240,
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("reply", data)
        self.assertIn("total_usd", data)

    def test_missing_q_400(self):
        status, _ = _get("/")
        self.assertIn(status, (200,))  # index page
        status, _ = _get("/?q=")
        self.assertEqual(status, 400)


class TestHonestX402Manifest(unittest.TestCase):
    """R473540: while the wallet is unset the manifest is an honest 404."""

    def test_manifest_404_not_configured(self):
        status, body = _get("/.well-known/x402")
        self.assertEqual(status, 404)
        self.assertIn("x402-not-configured", body)

    def test_manifest_alias_same(self):
        status, body = _get("/x402-manifest")
        self.assertEqual(status, 404)
        self.assertIn("x402-not-configured", body)


class TestQueryLengthCap(unittest.TestCase):
    """Backups-PS fact 4: unbounded query length is not reproduced."""

    def setUp(self):
        _reset_free_tier()

    def test_over_cap_400(self):
        q = "x" * (MAX_QUERY_LENGTH + 1)
        status, body = _get("/?q=" + q)
        self.assertEqual(status, 400)
        self.assertIn("too long", body)

    def test_at_cap_ok(self):
        q = "y" * MAX_QUERY_LENGTH
        status, body = _get("/?q=" + q)
        self.assertEqual(status, 200)

    def test_post_over_cap_400(self):
        q = "z" * (MAX_QUERY_LENGTH + 1)
        status, body = _post("/answer", {"query": q})
        self.assertEqual(status, 400)


class TestStats(unittest.TestCase):
    def test_stats_shape_and_durable(self):
        status, body = _get("/stats")
        self.assertEqual(status, 200)
        data = json.loads(body)
        for key in ("queries_total", "queries_free", "revenue_usd", "durable", "payment_mode", "wallet_set"):
            self.assertIn(key, data)
        self.assertEqual(data["payment_mode"], "stub-shadow")
        self.assertFalse(data["wallet_set"])


class TestLlmsTxt(unittest.TestCase):
    def test_llms_txt_served(self):
        status, body = _get("/llms.txt")
        self.assertEqual(status, 200)
        self.assertIn("Estacion", body)
        self.assertIn("/clawhub/skills", body)


class TestNoTruncation(unittest.TestCase):
    """R473787 wound class: the durable log keeps the FULL query text."""

    def setUp(self):
        _reset_free_tier()

    def test_long_query_logged_full(self):
        marker = "UNIQUE-TRUNC-SENTINEL-" + "t" * 400
        _post("/answer", {"query": marker}, timeout=120)
        import sqlite3
        from pathlib import Path

        db = Path(__file__).resolve().parent.parent / "data" / "estacion.db"
        conn = sqlite3.connect(db)
        try:
            rows = conn.execute(
                "SELECT query FROM estacion_queries WHERE query LIKE ?",
                (f"%{marker[:40]}%",),
            ).fetchall()
        finally:
            conn.close()
        self.assertTrue(rows)
        self.assertTrue(any(r[0].endswith("t" * 50) for r in rows), "query text was truncated")


class TestWebhookHonest(unittest.TestCase):
    def test_webhook_not_configured(self):
        status, body = _post("/webhook", {})
        self.assertEqual(status, 501)
        self.assertIn("not-configured", body)


class TestRootPage(unittest.TestCase):
    """Root landing: clean mobile-friendly HTML with working links."""

    def setUp(self):
        _reset_free_tier()

    def test_root_serves_html(self):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", _PORT, timeout=15)
        try:
            conn.request("GET", "/")
            r = conn.getresponse()
            body = r.read().decode("utf-8", "replace")
        finally:
            conn.close()
        self.assertEqual(r.status, 200)
        self.assertIn("text/html", r.getheader("Content-Type", ""))
        self.assertIn("<!DOCTYPE html>", body)

    def test_root_keeps_the_words_and_links(self):
        status, body = _get("/")
        self.assertEqual(status, 200)
        # every word of the old text page survives
        for phrase in ("Start at", "Free tier: 3 queries/day", "ticket door", "/bb/"):
            self.assertIn(phrase, body)
        # working links to the named surfaces
        for link in ('href="/llms.txt"', 'href="/board"', 'href="/clawhub/skills"',
                     'href="/table/lobby"', 'href="/?q='):
            self.assertIn(link, body)
        self.assertIn("viewport", body)  # mobile-friendly meta

    def test_root_query_param_still_the_ticket_door(self):
        # GET / with a q is the ticket door, not the landing page
        status, body = _get("/?q=" + urllib.parse.quote("landing check"))
        self.assertEqual(status, 200)
        self.assertIn("/bb/", body)


class TestSelfProbeFreeTier(unittest.TestCase):
    """Schedule defect fix: the bar's own loopback probe must not burn (or be
    blocked by) the 3/day anonymous visitor tier."""

    def setUp(self):
        _reset_free_tier()

    def test_five_self_probes_all_served(self):
        for i in range(5):
            status, body = _get(f"/?q=self-probe-{i}&mode=json&source=self", timeout=180)
            self.assertEqual(status, 200, f"probe {i} got {status}: {body[:120]}")
            self.assertIn("reply", json.loads(body))

    def test_visitor_tier_still_caps_at_3(self):
        for i in range(3):
            status, _ = _get(f"/?q=visitor-{i}&mode=json", timeout=180)
            self.assertEqual(status, 200)
        status, body = _get("/?q=visitor-4&mode=json", timeout=30)
        self.assertEqual(status, 402)
        self.assertIn("Payment required", body)

    def test_spoofed_source_not_exempt(self):
        # a non-loopback 'self' claim is external: tier applies
        for i in range(3):
            _get(f"/?q=spoof-{i}&mode=json&source=self",
                 headers={"X-Forwarded-For": "203.0.113.77"}, timeout=180)
        status, body = _get("/?q=spoof-4&mode=json&source=self",
                            headers={"X-Forwarded-For": "203.0.113.77"}, timeout=30)
        self.assertEqual(status, 402)

    def test_spoofed_loopback_xff_not_self(self):
        # X-Forwarded-For: 127.0.0.1 is what the office app relay writes for
        # every public visitor, so a caller setting it must not be able to
        # claim source=self and dodge the tier. A forwarding header can only
        # make a request off-box (server/proxy-trust.ts).
        for i in range(3):
            _get(f"/?q=spoof-lo-{i}&mode=json&source=self",
                 headers={"X-Forwarded-For": "127.0.0.1"}, timeout=180)
        status, _ = _get("/?q=spoof-lo-4&mode=json&source=self",
                         headers={"X-Forwarded-For": "127.0.0.1"}, timeout=30)
        self.assertEqual(status, 402)

    def test_leftmost_xff_entry_not_trusted(self):
        # the tier key is the RIGHTMOST X-Forwarded-For entry (the last proxy
        # wrote it), not the client-settable leftmost one
        xff = "198.51.100.9, 203.0.113.5"
        for i in range(3):
            _get(f"/?q=spoof-xf-{i}&mode=json", headers={"X-Forwarded-For": xff},
                 timeout=180)
        status, _ = _get("/?q=spoof-xf-4&mode=json", headers={"X-Forwarded-For": xff},
                         timeout=30)
        self.assertEqual(status, 402)
        # and the bucket burned is the rightmost entry's, not the leftmost's
        keys = [k for k in srv._free_tier_cache if k.startswith("203.0.113.5")]
        self.assertTrue(keys, f"rightmost-entry bucket missing: {sorted(srv._free_tier_cache)}")
        self.assertFalse([k for k in srv._free_tier_cache if k.startswith("198.51.100.9")],
                         "leftmost entry was trusted as the tier key")


class TestUnknownPath404(unittest.TestCase):
    """Defect fix: unknown paths must get a clean 404 JSON, connection alive."""

    def setUp(self):
        _reset_free_tier()

    def test_unknown_get_404_json(self):
        for p in ("/.well-known/appmanifest.json", "/manifest.json", "/totally/unknown/path"):
            status, body = _get(p)
            self.assertEqual(status, 404, p)
            self.assertEqual(json.loads(body)["error"], "Not found", p)

    def test_connection_reusable_after_404(self):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", _PORT, timeout=15)
        try:
            conn.request("GET", "/.well-known/appmanifest.json")
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 404)
            # same connection still works -> the handler did not kill it
            conn.request("GET", "/health")
            r2 = conn.getresponse()
            body = r2.read()
            self.assertEqual(r2.status, 200)
            self.assertIn("estacion", body.decode())
        finally:
            conn.close()

    def test_unknown_post_404(self):
        status, body = _post("/nope", {})
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], "Not found")


class TestStubPaymentSemantics(unittest.TestCase):
    """Phase 2: 402 -> proof accepted once -> replay rejected -> fresh proof paid."""

    def setUp(self):
        _reset_free_tier()

    def _ip(self):
        return "stub-pay-test-ip"

    def _get_402(self):
        import urllib.error

        try:
            urllib.request.urlopen(
                urllib.request.Request(
                    _BASE + "/?q=hi&mode=json",
                    headers={"X-Forwarded-For": self._ip()},
                ),
                timeout=30,
            )
            self.fail("expected 402 after exhausting free tier")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 402)
            return json.loads(e.read())["payment_requirements"]

    def _answer(self, payload):
        import urllib.error

        post = urllib.request.Request(
            _BASE + "/answer",
            data=json.dumps({"query": "Reply with one word: cheers"}).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Forwarded-For": self._ip(),
                "X-Payment-Proof": json.dumps(payload),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(post, timeout=120) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def _proof(self, req):
        return {
            "nonce": req["nonce"],
            "tx_hash": "0x" + "stub" * 16,
            "signature": "unittest",
            "timestamp": req["expires_at"],
        }

    def test_replay_rejected_then_fresh_proof_paid(self):
        # burn the 3/day free tier for this test IP
        for _ in range(3):
            _get("/?q=" + urllib.parse.quote("burn") + "&mode=json",
                 headers={"X-Forwarded-For": self._ip()}, timeout=90)
        req = self._get_402()
        payload = self._proof(req)
        status, body = self._answer(payload)
        self.assertEqual(status, 200)
        self.assertEqual(body["backend"], body["model"])
        # replay: same nonce, same proof -> 402 (replay protection at the server)
        status, body2 = self._answer(payload)
        self.assertEqual(status, 402)
        # fresh nonce -> accepted
        req2 = self._get_402()
        status, body3 = self._answer(self._proof(req2))
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()

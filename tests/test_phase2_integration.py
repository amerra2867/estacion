"""Phase 2 integration: trail persistence across reload, /models costs,
/clawhub/skills breadth, x402 stub client rehearsal, CLI surface.

Hermetic (test/hermetic-suite): one shared ephemeral-port server from
_bootstrap, stub lanes — no pollinations/opencode network calls. The CLI
subprocesses are offline by design (explain/benchmark never call a backend)."""
import json
import os
import os as _os
import subprocess
import sys
import sys as _sys
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402  (must precede estacion imports)

from estacion import trail_store  # noqa: E402

_BASE = None


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def tearDownModule():
    H.reset_tier()


def _reset_free_tier():
    H.reset_tier()


def _get(path, timeout=15):
    try:
        with urllib.request.urlopen(_BASE + path, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class TestTrailPersistence(unittest.TestCase):
    def test_visit_survives_reload(self):
        _reset_free_tier()
        _get("/table/lobby?q=persist-check&X-Visitor-ID=phase2")
        fresh = trail_store.load_or_default()
        self.assertGreaterEqual(fresh.tables["lobby"].visit_count, 1)
        # and a brand-new in-memory trail loads the persisted counts
        self.assertGreaterEqual(
            fresh.summary()["total_visits"], 1
        )

    def test_unknown_table_404(self):
        _reset_free_tier()
        status, body = _get("/table/nonexistent")
        self.assertEqual(status, 404)
        self.assertIn("available", body)


class TestModels(unittest.TestCase):
    def test_models_show_costs(self):
        _reset_free_tier()
        status, body = _get("/models")
        self.assertEqual(status, 200)
        data = json.loads(body)
        backends = data["backends"]
        self.assertIn("pollinations", backends)
        self.assertEqual(backends["pollinations"]["cost_per_1k_usd"], 0.0)


class TestClawhubBreadth(unittest.TestCase):
    def test_skills_listed_with_descriptions(self):
        _reset_free_tier()
        status, body = _get("/clawhub/skills")
        self.assertEqual(status, 200)
        skills = json.loads(body)["skills"]
        ids = {s["id"] for s in skills}
        self.assertIn("barkeeper-routing", ids)
        self.assertIn("candy-trail-protocol", ids)
        by_id = {s["id"]: s for s in skills}
        self.assertTrue(by_id["barkeeper-routing"]["description"])
        self.assertTrue(by_id["candy-trail-protocol"]["description"])

    def test_skill_content_served(self):
        _reset_free_tier()
        status, body = _get("/clawhub/skills/candy-trail-protocol")
        self.assertEqual(status, 200)
        self.assertIn("Candy Trail", body)

    def test_unknown_skill_404(self):
        _reset_free_tier()
        status, body = _get("/clawhub/skills/nope")
        self.assertEqual(status, 404)


class TestX402StubClientScript(unittest.TestCase):
    def test_build_payload_echos_nonce(self):
        import estacion_x402_client as client

        req = {"nonce": "abc123", "price": 0.001, "resource": "/answer"}
        payload = client.build_payment_payload(req)
        self.assertEqual(payload["nonce"], "abc123")
        self.assertTrue(payload["tx_hash"])
        header = client.proof_header(payload)
        import base64 as b64

        decoded = json.loads(b64.b64decode(header))
        self.assertEqual(decoded["nonce"], "abc123")

    def test_rejects_non_stub_requirements(self):
        import estacion_x402_client as client

        with self.assertRaises(ValueError):
            client.build_payment_payload({"foo": 1})

    def test_rehearsal_against_running_bar(self):
        """Full stub round trip, hermetic: burn the visitor tier with the stub
        lane (instant), then the client script must walk 402 -> proof -> paid.

        Previously this warmed the REAL free tier through pollinations/opencode
        with 90 s timeouts and accepted either branch — the suite's hang."""
        _reset_free_tier()
        import estacion_x402_client as client

        # the client sends no XFF -> loopback tier bucket; burn exactly 3 of it
        for i in range(3):
            status, _ = _get("/?q=" + urllib.parse.quote(f"client warm {i}") + "&mode=json")
            # stub-lane serve; a 402 here would mean tier drift
            self.assertEqual(status, 200)
        out = client.rehearse(_BASE)
        self.assertEqual(out["result"], "stub-paid answer")
        self.assertIn("reply", out["answer"])
        self.assertIn(H.STUB_REPLY_MARK, out["answer"]["reply"])
        self.assertEqual(out["answer"]["backend"], out["answer"]["model"])


class TestCliScript(unittest.TestCase):
    def test_cli_explain(self):
        script = str(Path(__file__).resolve().parent.parent / "scripts" / "estacion_cli.py")
        out = subprocess.run(
            [sys.executable, script, "explain", "write a python script"],
            capture_output=True, text=True, timeout=30,
            env={**os.environ, "ESTACION_DATA_DIR": str(H.db_path().parent)},
        )
        self.assertEqual(out.returncode, 0)
        data = json.loads(out.stdout)
        self.assertEqual(data["classified_type"], "code")

    def test_cli_benchmark(self):
        script = str(Path(__file__).resolve().parent.parent / "scripts" / "estacion_cli.py")
        out = subprocess.run(
            [sys.executable, script, "benchmark", "what is x|write a poem"],
            capture_output=True, text=True, timeout=30,
            env={**os.environ, "ESTACION_DATA_DIR": str(H.db_path().parent)},
        )
        self.assertEqual(out.returncode, 0)
        data = json.loads(out.stdout)
        self.assertEqual(len(data), 2)


if __name__ == "__main__":
    unittest.main()

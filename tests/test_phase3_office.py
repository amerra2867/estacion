"""Phase 3 tests: /board drop surface, self-query source marking, lobby bridge
disabled-by-default + outbox semantics, self-query script."""
import json
import os
import os as _os
import sys as _sys
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request

_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402  (hermetic env + stub lanes BEFORE estacion use)

import estacion.server as srv  # noqa: E402
from estacion import lobby_bridge, paths  # noqa: E402

_BASE = None


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def tearDownModule():
    H.reset_tier()  # shared server torn down once by bootstrap atexit


def _reset_free_tier():
    srv._free_tier_cache.clear()


def _get(path, headers=None, timeout=15):
    try:
        req = urllib.request.Request(_BASE + path, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class TestPaths(unittest.TestCase):
    def test_data_dir_env_override(self):
        with unittest.mock.patch.dict(os.environ, {"ISOMUX_APP_DATA_DIR": "/tmp/estacion-app-data"}):
            self.assertEqual(str(paths.data_dir()), "/tmp/estacion-app-data")

    def test_app_dir_beats_estacion_dir(self):
        with unittest.mock.patch.dict(os.environ, {
            "ISOMUX_APP_DATA_DIR": "/tmp/estacion-app-wins",
            "ESTACION_DATA_DIR": "/tmp/estacion-loses",
        }):
            self.assertEqual(str(paths.data_dir()), "/tmp/estacion-app-wins")

    def test_default_is_cwd_relative_never_package_parent(self):
        """Audit F5 (fixed in packaging #7): standalone default is ./data under the
        WORKING directory — a pip install must never resolve into site-packages."""
        _quiet_worker()
        import tempfile
        old_cwd = os.getcwd()
        saved = {k: os.environ.pop(k, None) for k in ("ISOMUX_APP_DATA_DIR", "ESTACION_DATA_DIR")}
        try:
            with tempfile.TemporaryDirectory() as td:
                os.chdir(td)
                resolved = str(paths.data_dir())
                self.assertEqual(resolved, os.path.join(td, "data"))
                self.assertNotIn("site-packages", resolved)
                self.assertNotIn("/estacion/tests", resolved)
        finally:
            os.chdir(old_cwd)
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_assets_helper_resolves_when_shipped(self):
        """package-assets PR (#10): paths.asset_path resolves in-package runtime
        assets and fails loudly for missing ones."""
        fn = getattr(paths, "asset_path", None)
        if fn is None:
            self.skipTest("package-assets not merged yet — nothing to assert")
        target = fn("skills", "barkeeper-routing.md")
        self.assertTrue(target.is_file(), f"asset not a file: {target}")
        with self.assertRaises(FileNotFoundError):
            fn("skills", "definitely-not-a-skill.md")

class TestBoardRoute(unittest.TestCase):
    def test_no_drop_honest(self):
        _reset_free_tier()
        drop = paths.data_dir() / "board.json"
        backup = drop.read_text() if drop.exists() else None
        if backup is not None:
            drop.unlink()
        try:
            status, body = _get("/board")
            self.assertEqual(status, 200)
            self.assertIn("no-drop-yet", body)
        finally:
            if backup is not None:
                drop.write_text(backup)

    def test_drop_served(self):
        drop = paths.data_dir() / "board.json"
        drop.write_text(json.dumps({"source": "office task board (read-only drop)",
                                    "count": 1, "tasks": [{"id": "t1", "title": "x"}]}))
        status, body = _get("/board")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["tasks"][0]["id"], "t1")


class TestSelfQueryMarking(unittest.TestCase):
    @staticmethod
    def _row_source(qname, deadline=10):
        # the durable row is the verdict; the counter is shared with the live
        # surface and other test processes, so it cannot be asserted on here
        import sqlite3
        end = time.time() + deadline
        while time.time() < end:
            with sqlite3.connect(str(srv._DB_FILE)) as con:
                row = con.execute(
                    "SELECT source FROM estacion_queries WHERE query = ?",
                    (qname,)).fetchone()
            if row is not None:
                return row[0]
            time.sleep(0.3)
        return None

    def test_loopback_self_marked(self):
        _reset_free_tier()
        qname = f"self-mark-check-{time.strftime('%H%M%S')}"
        # ticket path (no mode=json): provenance is logged at intake, before
        # the model call, so a slow free lane cannot fail the assertion
        status, body = _get(f"/?q={qname}&source=self", timeout=15)
        self.assertEqual(status, 200)
        self.assertEqual(self._row_source(qname), "self")

    def test_non_loopback_cannot_mark_self(self):
        # the loopback guard: source=self from a spoofed X-Forwarded-For stays external
        _reset_free_tier()
        qname = f"spoof-check-{time.strftime('%H%M%S')}"
        status, _ = _get(f"/?q={qname}&source=self",
                         headers={"X-Forwarded-For": "203.0.113.9"}, timeout=15)
        self.assertEqual(status, 200)
        self.assertEqual(self._row_source(qname), "external")


def _quiet_worker():
    """Hermetic barrier: the shared server's ticket worker calls
    lobby_bridge.publish("ticket-answered", ...) asynchronously. Wait until the
    answer queue drains so its outbox writes/rate slots cannot interleave."""
    H.srv._answer_queue.join()


class TestLobbyBridge(unittest.TestCase):
    def test_disabled_by_default_writes_nothing(self):
        _quiet_worker()
        outbox = paths.data_dir() / "lobby-outbox.jsonl"
        before = outbox.read_text() if outbox.exists() else ""
        wrote = lobby_bridge.publish("ticket-answered", "should not write")
        self.assertFalse(wrote)
        after = outbox.read_text() if outbox.exists() else ""
        self.assertEqual(before, after)

    def test_enabled_writes_and_drains(self):
        _quiet_worker()
        cfg = lobby_bridge.load_config()
        lobby_bridge.save_config({**cfg, "enabled": True})
        try:
            self.assertTrue(lobby_bridge.publish("ticket-answered", "hello lobby"))
            events = lobby_bridge.peek()
            self.assertTrue(events)
            drained = lobby_bridge.drain()
            self.assertTrue(any(e["detail"] == "hello lobby" for e in drained),
                            f"event missing from drain: {drained}")
            self.assertEqual(lobby_bridge.peek(), [])
        finally:
            lobby_bridge.save_config(cfg)  # restore disabled state

    def test_rate_limit(self):
        _quiet_worker()
        cfg = lobby_bridge.load_config()
        lobby_bridge._RateLimiter._recent.clear()  # fresh window for this test
        lobby_bridge.save_config({**cfg, "enabled": True, "max_notes_per_hour": 2})
        try:
            self.assertTrue(lobby_bridge.publish("e1", "a"))
            lobby_bridge.drain()
            self.assertTrue(lobby_bridge.publish("e2", "b"))
            lobby_bridge.drain()
            self.assertFalse(lobby_bridge.publish("e3", "c"))  # 3rd within the hour
            lobby_bridge.drain()
        finally:
            lobby_bridge.save_config(cfg)


class TestSelfQueryScript(unittest.TestCase):
    def test_probe_runs_and_marks_self(self):
        import estacion_self_query as sq

        _reset_free_tier()
        record = sq.probe(_BASE, timeout=15)
        self.assertTrue(record["ok"], record.get("error"))
        self.assertIn("service", record["health"])
        self.assertIn("reply", record["answer"])


if __name__ == "__main__":
    unittest.main()

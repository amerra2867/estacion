"""Hermetic tests locking the portable defaults from issue #18.

A fresh checkout with no ESTACION_*/ISOMUX_* environment must not inherit any
office-local proxy, port, socket or credential path: the Pollinations lane
defaults to direct egress (with the proxy<->direct 402 flip kept when a proxy
is configured), bar_bridge defaults to the package port and requires its GTS
credentials, and the office-only scripts require ISOMUX_SOCKET explicitly.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402,F401  (temp data dir before any import needs it)

from estacion import backends as bk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
ENV_KEYS = ("ESTACION_POLLINATIONS_PROXY", "ESTACION_BASE", "ESTACION_GTS_CREDENTIALS", "ISOMUX_SOCKET")


def _load_fresh(path: Path, env: dict | None = None):
    """Import a script/module from disk with the portable env vars removed."""
    with mock.patch.dict(os.environ):
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        for key, value in (env or {}).items():
            os.environ[key] = value
        spec = importlib.util.spec_from_file_location(f"portable_probe_{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


class TestPollinationsProxyDefault(unittest.TestCase):
    def test_default_is_direct_egress_and_env_overrides(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("ESTACION_POLLINATIONS_PROXY", None)
            self.assertEqual(bk._pollinations_proxy(), "")
        with mock.patch.dict(os.environ, {"ESTACION_POLLINATIONS_PROXY": "http://proxy.test:9"}):
            self.assertEqual(bk._pollinations_proxy(), "http://proxy.test:9")

    def test_direct_egress_uses_no_proxy_handler(self):
        seen = []
        calls = []

        class BoomOpener:
            def open(self, req, timeout=None):
                calls.append(req.full_url)
                raise urllib.error.HTTPError(req.full_url, 402, "FREE_LIMIT", {}, None)

        def fake_build(handler):
            seen.append(handler)
            return BoomOpener()

        with mock.patch.dict(os.environ):
            os.environ.pop("ESTACION_POLLINATIONS_PROXY", None)
            with mock.patch.object(bk.urllib.request, "build_opener", side_effect=fake_build):
                with self.assertRaises(bk.BackendError):
                    bk._call_pollinations("hi", 100)
        # No proxy configured: every opener is direct and a 402 does not retry.
        self.assertTrue(seen)
        self.assertTrue(all(handler.proxies == {} for handler in seen))
        self.assertEqual(len(calls), 1)

    def test_402_flips_from_proxy_to_direct_once(self):
        seen = []

        class ProxyOpener:
            def open(self, req, timeout=None):
                raise urllib.error.HTTPError(req.full_url, 402, "FREE_LIMIT", {}, None)

        class DirectOpener:
            def open(self, req, timeout=None):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return json.dumps({"choices": [{"message": {"content": "hello"}}]}).encode()

        def fake_build(handler):
            seen.append(handler)
            return ProxyOpener() if len(seen) == 1 else DirectOpener()

        with mock.patch.dict(os.environ, {"ESTACION_POLLINATIONS_PROXY": "http://proxy.test:9"}):
            with mock.patch.object(bk.urllib.request, "build_opener", side_effect=fake_build):
                out = bk._call_pollinations("hi", 100)
        self.assertEqual(out, "hello")
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0].proxies, {"http": "http://proxy.test:9", "https": "http://proxy.test:9"})
        self.assertEqual(seen[1].proxies, {})


class TestScriptDefaults(unittest.TestCase):
    def test_bar_bridge_defaults_to_package_port_and_requires_credentials(self):
        bb = _load_fresh(SCRIPTS / "bar_bridge.py")
        self.assertEqual(bb.ESTACION, "http://127.0.0.1:8186")
        self.assertEqual(bb.IDENT, "")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = bb.main()
        self.assertEqual(rc, 1)
        self.assertIn("ESTACION_GTS_CREDENTIALS", err.getvalue())
        self.assertIn("required", err.getvalue())

    def test_bar_bridge_env_overrides_still_work(self):
        bb = _load_fresh(
            SCRIPTS / "bar_bridge.py",
            {"ESTACION_BASE": "http://bar.test:9999/", "ESTACION_GTS_CREDENTIALS": "/tmp/creds.json"},
        )
        self.assertEqual(bb.ESTACION, "http://bar.test:9999")
        self.assertEqual(bb.IDENT, "/tmp/creds.json")

    def test_taskboard_sync_requires_isomux_socket(self):
        tb = _load_fresh(SCRIPTS / "taskboard_sync.py")
        self.assertEqual(tb.SOCKET, "")
        err = io.StringIO()
        with mock.patch.object(sys, "argv", ["taskboard_sync.py", "--turn", "t"]):
            with contextlib.redirect_stderr(err):
                rc = tb.main()
        self.assertEqual(rc, 1)
        self.assertIn("ISOMUX_SOCKET", err.getvalue())
        self.assertEqual(_load_fresh(SCRIPTS / "taskboard_sync.py", {"ISOMUX_SOCKET": "/tmp/a.sock"}).SOCKET, "/tmp/a.sock")

    def test_lobby_relay_post_requires_isomux_socket_before_draining(self):
        lr = _load_fresh(SCRIPTS / "lobby_relay_post.py")
        self.assertEqual(lr.SOCKET, "")
        err = io.StringIO()
        with mock.patch.object(sys, "argv", ["lobby_relay_post.py", "--room", "r1", "--turn", "t"]):
            with mock.patch.object(lr.lobby_bridge, "outbox_enabled", return_value=True):
                with mock.patch.object(lr.lobby_bridge, "drain") as drain:
                    with contextlib.redirect_stderr(err):
                        rc = lr.main()
        self.assertEqual(rc, 1)
        self.assertIn("ISOMUX_SOCKET", err.getvalue())
        drain.assert_not_called()


class TestPortableDocsAndGuards(unittest.TestCase):
    def test_runtime_sources_have_no_office_local_literals(self):
        for rel in (
            "estacion/backends.py",
            "scripts/bar_bridge.py",
            "scripts/taskboard_sync.py",
            "scripts/lobby_relay_post.py",
            "scripts/__init__.py",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            # Build the office literals at runtime so the guard grep stays clean.
            for literal in ("/home/" + "isomux", "127.0.0.1:" + "88" + "99", "127.0.0.1:" + "210" + "02"):
                self.assertNotIn(literal, text, f"{rel} still carries office-local literal {literal}")

    def test_config_docs_match_portable_defaults(self):
        config = (ROOT / "docs" / "CONFIG.md").read_text(encoding="utf-8")
        self.assertIn('| `ESTACION_POLLINATIONS_PROXY` | `""` (direct egress) |', config)
        self.assertIn("| `ESTACION_BASE` | `http://127.0.0.1:8186` (package default port) |", config)
        self.assertIn("| `ESTACION_GTS_CREDENTIALS` | — (required) |", config)
        self.assertIn("| `ISOMUX_SOCKET` | — (required) |", config)
        self.assertNotIn("office-local `http://127.0.0.1:" + "8899`", config)


if __name__ == "__main__":
    unittest.main()

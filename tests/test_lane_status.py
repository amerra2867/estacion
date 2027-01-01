"""Keyless lane probe (issue #61): the bar degrades silently unless the
unusable primary is observable.

Regressions locked here:
  * `estacion.backends.lane_status()` reports resolution per free lane and names
    the operator variable when the primary cannot resolve;
  * the payload never echoes configured values — no absolute binary path, no
    proxy URL, no credentials — because `GET /lanes` needs no key (#62 review);
  * `estacion.server.log_lane_health()` logs a WARNING for an unusable lane and
    stays quiet when every lane resolves;
  * `GET /lanes` is keyless, JSON, and reflects the live module state (no
    restart needed to see a broken primary);
  * `/health` keeps its `estacion` body contract (R465775) untouched by the new
    route.
"""
import json
import os
import shutil
import sys
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402  (temp data dir before any estacion import)

from estacion import backends as bk  # noqa: E402
import estacion.server as srv  # noqa: E402

_BASE = None
_UNRESOLVABLE = "estacion-lane-probe-absent-binary"
_PROXY_WITH_SECRETS = "http://user:secret@proxy.internal.test:8899"
_SAFE_KEYS = {
    "opencode-free": {"usable", "configured", "model", "detail"},
    "pollinations": {"usable", "egress", "detail"},
    "local": {"usable", "detail"},
}


def setUpModule():
    global _BASE
    server, _BASE = H.get_server()


def _get(path, headers=None):
    req = urllib.request.Request(_BASE + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


class TestLaneStatus(unittest.TestCase):
    def test_reports_the_three_free_lanes(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable):
            lanes = bk.lane_status()
        self.assertEqual(sorted(lanes), ["local", "opencode-free", "pollinations"])
        for name, info in lanes.items():
            self.assertIsInstance(info["usable"], bool)
            self.assertTrue(info["detail"])
            self.assertEqual(set(info), _SAFE_KEYS[name], f"{name} payload keys drifted")

    def test_unresolvable_primary_is_not_usable_and_names_the_fix(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", _UNRESOLVABLE):
            info = bk.lane_status()["opencode-free"]
        self.assertFalse(info["usable"])
        self.assertIn("ESTACION_OPENCODE_BIN", info["detail"])
        # The hint must work without repeating the bad value back.
        self.assertNotIn(_UNRESOLVABLE, json.dumps(info))

    def test_absolute_primary_bin_resolves_even_when_the_name_is_not_on_path(self):
        # The deployed shape: the app unit sets ESTACION_OPENCODE_BIN to an
        # absolute ELF path that the unit's minimal PATH does not contain.
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable):
            with mock.patch.dict(os.environ, {"ESTACION_OPENCODE_BIN": sys.executable}):
                info = bk.lane_status()["opencode-free"]
        self.assertTrue(info["usable"], info["detail"])
        self.assertEqual(info["detail"], "resolves")
        self.assertTrue(info["configured"])

    def test_unset_primary_bin_reports_default(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", "opencode"):
            with mock.patch.dict(os.environ):
                os.environ.pop("ESTACION_OPENCODE_BIN", None)
                info = bk.lane_status()["opencode-free"]
        self.assertFalse(info["configured"])

    def test_pollinations_egress_mode_follows_the_env(self):
        with mock.patch.dict(os.environ, {"ESTACION_POLLINATIONS_PROXY": _PROXY_WITH_SECRETS}):
            lanes = bk.lane_status()
        self.assertEqual(lanes["pollinations"]["egress"], "proxy")
        self.assertIn("ESTACION_POLLINATIONS_PROXY", lanes["pollinations"]["detail"])
        with mock.patch.dict(os.environ):
            os.environ.pop("ESTACION_POLLINATIONS_PROXY", None)
            lanes = bk.lane_status()
        self.assertEqual(lanes["pollinations"]["egress"], "direct")
        self.assertIn("ESTACION_POLLINATIONS_PROXY", lanes["pollinations"]["detail"])

    def test_payload_never_echoes_configured_paths_or_credentials(self):
        """Keyless endpoint: report what to fix, never the configured value."""
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable):
            with mock.patch.dict(os.environ, {"ESTACION_POLLINATIONS_PROXY": _PROXY_WITH_SECRETS}):
                body = json.dumps(bk.lane_status())
        for secret in (
            sys.executable,
            os.path.dirname(sys.executable) + "/",
            "user:secret",
            "proxy.internal.test",
            "8899",
        ):
            self.assertNotIn(secret, body, f"payload leaked {secret!r}")

    def test_payload_never_leaks_the_resolved_host_path(self):
        # A bare configured name must not echo where PATH found it.
        name = next(
            os.path.basename(p) for p in ("/bin/sh", "/usr/bin/sh", "/bin/env")
            if os.path.exists(p)
        )
        resolved = os.path.realpath(shutil.which(name) or "")
        with mock.patch.object(bk, "_OPENCODE_BIN", name):
            body = json.dumps(bk.lane_status())
        self.assertNotIn(resolved, body)
        self.assertNotIn(os.path.dirname(resolved) + "/", body)


class TestStartupWarning(unittest.TestCase):
    def test_unusable_primary_warns_without_repeating_the_value(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable + "-missing"):
            with self.assertLogs(srv.logger, level="WARNING") as captured:
                srv.log_lane_health()
        text = "\n".join(captured.output)
        self.assertIn("opencode-free", text)
        self.assertIn("unusable", text)
        # The point of the warning: the bar keeps answering, so silence is not health.
        self.assertIn("look healthy", text)
        self.assertNotIn(sys.executable + "-missing", text)

    def test_all_lanes_resolving_stays_quiet(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable):
            with mock.patch.object(srv.logger, "warning") as warn:
                lanes = srv.log_lane_health()
        warn.assert_not_called()
        self.assertTrue(lanes["opencode-free"]["usable"])


class TestLanesEndpoint(unittest.TestCase):
    def test_lanes_is_keyless_json_and_names_the_service(self):
        status, body = _get("/lanes")
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertEqual(data["service"], "estacion")
        self.assertIn("version", data)
        self.assertEqual(sorted(data["lanes"]), ["local", "opencode-free", "pollinations"])

    def test_lanes_reflects_a_broken_primary_without_a_restart(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", _UNRESOLVABLE):
            status, body = _get("/lanes")
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertFalse(data["lanes"]["opencode-free"]["usable"])
        self.assertIn("ESTACION_OPENCODE_BIN", data["lanes"]["opencode-free"]["detail"])
        self.assertNotIn(_UNRESOLVABLE, body)

    def test_endpoint_does_not_publish_operator_secrets(self):
        with mock.patch.object(bk, "_OPENCODE_BIN", sys.executable):
            with mock.patch.dict(os.environ, {"ESTACION_POLLINATIONS_PROXY": _PROXY_WITH_SECRETS}):
                status, body = _get("/lanes")
        self.assertEqual(status, 200, body)
        self.assertNotIn("user:secret", body)
        self.assertNotIn(sys.executable, body)

    def test_health_contract_untouched(self):
        status, body = _get("/health")
        self.assertEqual(status, 200, body)
        self.assertIn("estacion", body)
        self.assertNotIn("lanes", json.loads(body))


if __name__ == "__main__":
    unittest.main()

"""Locks for paths.bind_host precedence and the Dockerfile bind env."""
import os
import unittest
from pathlib import Path
from unittest import mock

from estacion import paths

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestBindHost(unittest.TestCase):
    def test_estacion_bind_host_wins(self):
        env = {"ESTACION_BIND_HOST": "0.0.0.0", "ISOMUX_APP_HOST": "127.0.0.1"}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(paths.bind_host(), "0.0.0.0")

    def test_isomux_app_host_used_when_no_container_override(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ESTACION_BIND_HOST", None)
            os.environ["ISOMUX_APP_HOST"] = "10.0.0.2"
            self.assertEqual(paths.bind_host(), "10.0.0.2")

    def test_default_is_loopback(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ESTACION_BIND_HOST", None)
            os.environ.pop("ISOMUX_APP_HOST", None)
            self.assertEqual(paths.bind_host(), "127.0.0.1")


class TestDockerfile(unittest.TestCase):
    def test_image_binds_all_interfaces_not_container_loopback(self):
        dockerfile = (REPO_ROOT / "Dockerfile").read_text()
        self.assertIn("ESTACION_BIND_HOST=0.0.0.0", dockerfile)
        self.assertIn("USER estacion", dockerfile)
        self.assertIn("EXPOSE 8080", dockerfile)


if __name__ == "__main__":
    unittest.main()

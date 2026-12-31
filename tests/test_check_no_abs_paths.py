"""Locks for scripts/check_no_abs_paths.py scope: docs, served assets, exemptions."""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import check_no_abs_paths as guard

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "check_no_abs_paths.py"


class TestCheckNoAbsPaths(unittest.TestCase):
    def _run(self, files: dict[str, str]):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, content in files.items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            script = root / "scripts" / "check_no_abs_paths.py"
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
            # Run from an unrelated cwd: roots must resolve from the script location.
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            return subprocess.run(
                [sys.executable, str(script)],
                cwd=elsewhere,
                capture_output=True,
                text=True,
                check=False,
            )

    def test_clean_tree_with_documented_examples_passes(self):
        result = self._run(
            {
                "docs/DEPLOYMENT.md": "home (`~/identities/gotosocial.json`,\n"
                "`~/.isomux/opencode/authority/authority.sock`)\n"
                "export ESTACION_DATA_DIR=/var/lib/estacion\n"
                "WorkingDirectory=/srv/estacion\n",
                "estacion/skills/tour.md": "See /health for liveness.\n",
                "estacion/barkeeper/prompt.md": "See /health for liveness.\n",
                "README.md": "pip install estacion-bar\n",
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_absolute_path_in_doc_fails(self):
        result = self._run({"docs/DEPLOYMENT.md": "see /home/office/some/path\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)

    def test_absolute_path_in_served_skill_fails(self):
        result = self._run({"estacion/skills/tour.md": "see /opt/office/secret\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("estacion/skills/tour.md:1:", result.stdout)

    def test_absolute_path_in_barkeeper_prompt_fails(self):
        result = self._run({"estacion/barkeeper/prompt.md": "see /home/office/prompt\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("estacion/barkeeper/prompt.md:1:", result.stdout)

    def test_absolute_path_in_readme_fails(self):
        result = self._run({"README.md": "see /tmp/office/path\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("README.md:1:", result.stdout)

    def test_home_relative_does_not_mask_absolute_path_on_same_line(self):
        result = self._run(
            {"docs/DEPLOYMENT.md": "see ~/identities/example and /home/office/path\n"}
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)

    def test_comma_form_home_relative_does_not_mask_absolute_path(self):
        result = self._run({"docs/DEPLOYMENT.md": "see ~/a,/home/office/b\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)

    def test_url_does_not_mask_absolute_path_on_same_line(self):
        result = self._run(
            {"docs/DEPLOYMENT.md": "See https://example.com/x and /home/office/secret\n"}
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)

    def test_deployment_example_does_not_mask_hyphenated_bigger_paths(self):
        result = self._run(
            {
                "docs/DEPLOYMENT.md": "WorkingDirectory=/srv/estacion-live/data\n"
                "Environment=ESTACION_DATA_DIR=/var/lib/estacion-prod/data\n"
            }
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)
        self.assertIn("docs/DEPLOYMENT.md:2:", result.stdout)

    def test_empty_target_set_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(guard, "REPO_ROOT", Path(tmp)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = guard.main()
        self.assertNotEqual(code, 0)
        self.assertIn("no target files found", out.getvalue())


if __name__ == "__main__":
    unittest.main()

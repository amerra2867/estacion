"""Locks for scripts/check_no_abs_paths.py scope: docs and served skills."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
            return subprocess.run(
                [sys.executable, str(SCRIPT)],
                cwd=root,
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
                "README.md": "pip install estacion-bar\n",
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_absolute_path_in_doc_fails(self):
        result = self._run(
            {
                "docs/DEPLOYMENT.md": "see /home/office/some/path\n",
            }
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)

    def test_absolute_path_in_served_skill_fails(self):
        result = self._run(
            {
                "estacion/skills/tour.md": "see /opt/office/secret\n",
            }
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("estacion/skills/tour.md:1:", result.stdout)

    def test_absolute_path_in_readme_fails(self):
        result = self._run(
            {
                "README.md": "see /tmp/office/path\n",
            }
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("README.md:1:", result.stdout)

    def test_home_relative_does_not_mask_absolute_path_on_same_line(self):
        result = self._run(
            {
                "docs/DEPLOYMENT.md": "see ~/identities/example and /home/office/path\n",
            }
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/DEPLOYMENT.md:1:", result.stdout)


if __name__ == "__main__":
    unittest.main()

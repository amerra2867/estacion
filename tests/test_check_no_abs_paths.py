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

# The published assets the guard must cover from #41 on: the Pages site, the
# root markdown set, the GitHub community files and the non-markdown assets
# shipped inside the wheel.
PUBLISHED_ASSETS = {
    "site/index.html": "<html><body>see /home/office/secret</body></html>\n",
    "site/404.html": "<html><body>see /home/office/secret</body></html>\n",
    "site/assets/logo.svg": '<svg><path d="/home/office/secret"/></svg>\n',
    "CHANGELOG.md": "see /home/office/secret\n",
    "SECURITY.md": "see /home/office/secret\n",
    "CODE_OF_CONDUCT.md": "see /home/office/secret\n",
    ".github/pull_request_template.md": "see /home/office/secret\n",
    "estacion/data/mcp_index.json": '{"record": "see /home/office/secret"}\n',
    "estacion/data/mcp_index.zone": "example. 60 IN TXT /home/office/secret\n",
    "estacion/web/theme.css": "body{background:url(/home/office/secret)}\n",
    "estacion/web/mark.svg": '<svg><path d="/home/office/secret"/></svg>\n',
}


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
                "estacion_server.py": "#!/usr/bin/env python3\nprint('ok')\n",
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_absolute_path_in_root_python_entrypoint_fails(self):
        result = self._run(
            {"estacion_server.py": "#!/usr/bin/env python3\nimport os\nsee /home/office/secret\n"}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("estacion_server.py:3:", result.stdout)

    def test_root_python_shebang_is_exempt(self):
        result = self._run(
            {"estacion_server.py": "#!/usr/bin/env python3\nprint('ok')\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_root_level_python_files_are_in_the_target_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "estacion_server.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (root / "future_entry.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "nested").mkdir()
            (root / "nested" / "deep.py").write_text("print('not root')\n", encoding="utf-8")
            targets = {p.relative_to(root).as_posix() for p in guard._targets(root)}
        self.assertIn("estacion_server.py", targets)
        self.assertIn("future_entry.py", targets)
        self.assertNotIn("nested/deep.py", targets)

    def test_repo_root_entrypoint_is_clean(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False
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

    def test_published_assets_with_absolute_path_fail(self):
        """#41: every published asset must be inside the scanned set."""
        for rel, content in PUBLISHED_ASSETS.items():
            with self.subTest(asset=rel):
                result = self._run({rel: content})
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"{rel}:1:", result.stdout)

    def test_clean_published_assets_pass(self):
        """#41: the exemptions still hold on the new asset classes."""
        result = self._run(
            {
                "site/index.html": '<a href="https://example.com/x">map</a>\n'
                "see ~/.isomux/opencode/authority/authority.sock\n",
                ".github/pull_request_template.md": "## What\n"
                "see https://example.com/x and ~/identities/example.json\n",
                "estacion/web/theme.css": 'body{background:url("/theme.css")}\n',
                "estacion/data/mcp_index.json": '{"record": "https://example.com/x"}\n',
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_url_comma_does_not_mask_absolute_path(self):
        """#41 residual: a path glued behind a URL token must still be seen."""
        result = self._run({"site/index.html": "see https://example.com/x,/home/office/secret\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("site/index.html:1:", result.stdout)

    def test_home_ref_colon_does_not_mask_absolute_path(self):
        """#41 residual: a colon-separated path behind a ~ reference must be seen."""
        result = self._run({"site/index.html": "PATH=~/bin:/home/office/bin\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("site/index.html:1:", result.stdout)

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

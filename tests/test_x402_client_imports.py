"""#22: scripts/estacion_x402_client.py must import urllib.* at the top.

`rehearse()` used `urllib.parse.quote` and `urllib.error.HTTPError` before the
module imported them — the late `import urllib.error` / `import urllib.parse`
lines sat below the function. It worked only because `urllib.request`
transitively registers those submodules on the `urllib` package object, which
is fragile under any import refactor and invisible to a quick read.

These tests lock the import order (no module-level import after the first
definition) and that the script still runs.
"""
import ast
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT = REPO_ROOT / "scripts" / "estacion_x402_client.py"


def _module_tree() -> ast.Module:
    return ast.parse(CLIENT.read_text(encoding="utf-8"))


class TestX402ClientImportOrder(unittest.TestCase):
    def test_no_module_level_import_after_the_first_definition(self):
        body = _module_tree().body
        definition_lines = [
            node.lineno
            for node in body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        self.assertTrue(definition_lines, "expected module-level definitions")
        first_definition = definition_lines[0]
        late = [
            node.lineno
            for node in body
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node.lineno > first_definition
        ]
        self.assertEqual(
            late, [], f"module-level imports after the first definition (line {first_definition}): {late}"
        )

    def test_urllib_submodules_are_imported_at_the_top(self):
        body = _module_tree().body
        imported: dict[str, int] = {}
        for node in body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.setdefault(alias.name, node.lineno)
        for name in ("urllib.request", "urllib.parse", "urllib.error"):
            self.assertIn(name, imported, f"{name} is not imported at module level")
        definition_lines = [
            node.lineno
            for node in body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        first_definition = definition_lines[0]
        for name, lineno in imported.items():
            if name.startswith("urllib"):
                self.assertLess(
                    lineno, first_definition, f"{name} is imported after the first definition"
                )

    def test_help_runs_clean(self):
        proc = subprocess.run(
            [sys.executable, str(CLIENT), "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(REPO_ROOT),
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("usage", proc.stdout.lower())


if __name__ == "__main__":
    unittest.main()

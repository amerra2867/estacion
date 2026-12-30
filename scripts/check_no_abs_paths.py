#!/usr/bin/env python3
"""Guard: no absolute filesystem path literals in source, docs or served skills.

The package must be host-portable: code defaults resolve relative to the
package (estacion.paths.asset_path) or the working directory (data), never to
a build host's filesystem. Env overrides may accept user-provided absolute
values — this check only rejects LITERALS in source.

Scanned: .py under estacion/ and scripts/; docs/*.md, README.md, AGENTS.md,
CONTRIBUTING.md and the served estacion/skills/*.md.

Exempt: shebang lines, URLs (http/https), docstring route examples that start
with a single slash for HTTP paths (e.g. "/health" — URL paths, not filesystem),
home-relative references (~/identities/..., ~/.isomux/...), and the documented
generic install/systemd placeholder paths in docs/DEPLOYMENT.md.
"""
from __future__ import annotations

import re
from pathlib import Path

# Alternation form so this file never contains a matching literal itself.
_ABSOLUTE_PREFIX = re.compile(r"/(home|tmp|srv|opt|var|etc|usr|root)/")
_URL = re.compile(r"https?://")
# Home-relative references are portable, not absolute literals.
_HOME_REF = re.compile(r"~/\S+")
# Generic install/systemd placeholders documented in docs/DEPLOYMENT.md.
_DOC_EXAMPLES = {
    "docs/DEPLOYMENT.md": re.compile(r"/(srv|var/lib)/estacion\b"),
}

_PY_DIRS = ("estacion", "scripts")
_MD_DIRS = ("docs", "estacion/skills")
_MD_FILES = ("README.md", "AGENTS.md", "CONTRIBUTING.md")


def _targets() -> list[Path]:
    files: list[Path] = []
    for d in _PY_DIRS:
        files.extend(sorted(Path(d).rglob("*.py")))
    for d in _MD_DIRS:
        files.extend(sorted(Path(d).glob("*.md")))
    files.extend(Path(f) for f in _MD_FILES if Path(f).is_file())
    return files


def main() -> int:
    bad: list[str] = []
    for f in _targets():
        if "__pycache__" in f.parts:
            continue
        doc_examples = _DOC_EXAMPLES.get(f.as_posix())
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("#!"):
                continue  # shebang
            if _URL.search(line):
                continue  # URLs exempt
            scrubbed = _HOME_REF.sub("", line)
            if doc_examples is not None:
                scrubbed = doc_examples.sub("", scrubbed)
            if _ABSOLUTE_PREFIX.search(scrubbed):
                bad.append(f"{f}:{i}: {line.strip()[:100]}")
    if bad:
        print("absolute filesystem path literals found:")
        print("\n".join(bad))
        return 1
    print("no absolute filesystem path literals in source, docs or served skills")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

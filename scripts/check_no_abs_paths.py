#!/usr/bin/env python3
"""Guard: no absolute filesystem path literals in source, docs or served skills.

The package must be host-portable: code defaults resolve relative to the
package (estacion.paths.asset_path) or the working directory (data), never to
a build host's filesystem. Env overrides may accept user-provided absolute
values — this check only rejects LITERALS in source.

Scanned (relative to the repository root, resolved from this file's location):
.py under estacion/ and scripts/; *.md under estacion/ and docs/;
README.md, AGENTS.md, CONTRIBUTING.md.

Exempt: shebang lines, URLs (http/https; the URL substring is scrubbed rather
than the whole line), docstring route examples that start with a single slash
for HTTP paths (e.g. "/health" — URL paths, not filesystem), home-relative
references (~/identities/..., ~/.isomux/...), and the documented generic
install/systemd placeholder paths in docs/DEPLOYMENT.md.
"""
from __future__ import annotations

import re
from pathlib import Path

# Alternation form so this file never contains a matching literal itself.
_ABSOLUTE_PREFIX = re.compile(r"/(home|tmp|srv|opt|var|etc|usr|root)/")
# Scrub only the URL token, not the whole line.
_URL = re.compile(r"https?://\S+")
# Home-relative references are portable, not absolute literals. Do not let a
# reference swallow a following separator-delimited absolute path.
_HOME_REF = re.compile(r"~/[^\s,;)\]]*")
# Generic install/systemd placeholders documented in docs/DEPLOYMENT.md.
_DOC_EXAMPLES = {
    "docs/DEPLOYMENT.md": re.compile(r"/(srv|var/lib)/estacion(?![-\w])"),
}

_PY_DIRS = ("estacion", "scripts")
_MD_DIRS = ("docs", "estacion")
_MD_FILES = ("README.md", "AGENTS.md", "CONTRIBUTING.md")

REPO_ROOT = Path(__file__).resolve().parents[1]


def _targets(root: Path) -> list[Path]:
    files: list[Path] = []
    for d in _PY_DIRS:
        files.extend(sorted((root / d).rglob("*.py")))
    for d in _MD_DIRS:
        files.extend(sorted((root / d).rglob("*.md")))
    for name in _MD_FILES:
        path = root / name
        if path.is_file():
            files.append(path)
    return files


def main() -> int:
    targets = _targets(REPO_ROOT)
    if not targets:
        print(f"check_no_abs_paths: no target files found under {REPO_ROOT}")
        return 2
    bad: list[str] = []
    for f in targets:
        if "__pycache__" in f.parts:
            continue
        rel = f.relative_to(REPO_ROOT).as_posix()
        doc_examples = _DOC_EXAMPLES.get(rel)
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("#!"):
                continue  # shebang
            scrubbed = _URL.sub("", line)
            scrubbed = _HOME_REF.sub("", scrubbed)
            if doc_examples is not None:
                scrubbed = doc_examples.sub("", scrubbed)
            if _ABSOLUTE_PREFIX.search(scrubbed):
                bad.append(f"{rel}:{i}: {line.strip()[:100]}")
    if bad:
        print("absolute filesystem path literals found:")
        print("\n".join(bad))
        return 1
    print("no absolute filesystem path literals in source, docs or served skills")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

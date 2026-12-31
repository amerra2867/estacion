#!/usr/bin/env python3
"""Guard: no absolute filesystem path literals in source, docs, site or shipped assets.

The package must be host-portable: code defaults resolve relative to the
package (estacion.paths.asset_path) or the working directory (data), never to
a build host's filesystem. Env overrides may accept user-provided absolute
values — this check only rejects LITERALS in source.

Scanned (relative to the repository root, resolved from this file's location):
- *.py under estacion/ and scripts/, plus root-level *.py entrypoints
  (e.g. estacion_server.py);
- *.md under docs/ and estacion/, every root-level *.md, and *.md under .github/;
- the published GitHub Pages text assets: site/**/*.html and site/**/*.svg;
- the non-markdown assets shipped inside the wheel: estacion/data/*.json,
  estacion/data/*.zone, estacion/web/*.css, estacion/web/*.svg.

Deliberately NOT scanned (documented here, not silently skipped):
- binary images (*.png under site/assets/ and assets/): this guard reads text
  assets, and their SVG twins are scanned;
- .github/*.yml: workflow definitions carry ephemeral build paths under the
  system temp dir by design;
- dist/ build artifacts: generated from the sources scanned above.

estacion/data/mcp_index.json and .zone are machine-produced, but they ship
inside the wheel, so they are scanned on purpose: an index refresh that leaks
a build-host path must fail the guard, not the readers.

Exempt: shebang lines, URLs (http/https; the URL token is scrubbed rather
than the whole line, and the token stops at a comma so a path glued behind a
URL is still seen), docstring route examples that start with a single slash
for HTTP paths (e.g. "/health" — URL paths, not filesystem), home-relative
references (~/identities/..., ~/.isomux/...; the token stops at a colon so a
colon-separated absolute path behind one is still seen), and the documented
generic install/systemd placeholder paths in docs/DEPLOYMENT.md.
"""
from __future__ import annotations

import re
from pathlib import Path

# Alternation form so this file never contains a matching literal itself.
_ABSOLUTE_PREFIX = re.compile(r"/(home|tmp|srv|opt|var|etc|usr|root)/")
# Scrub only the URL token, not the whole line. The token stops at a comma so
# a path glued behind a URL (URL,comma,path) is not swallowed with it.
_URL = re.compile(r"https?://[^\s,;)\]]*")
# Home-relative references are portable, not absolute literals. Do not let a
# reference swallow a following separator-delimited absolute path; the token
# stops at a colon so a colon-separated path behind one is not swallowed.
_HOME_REF = re.compile(r"~/[^\s,;):\]]*")
# Generic install/systemd placeholders documented in docs/DEPLOYMENT.md.
_DOC_EXAMPLES = {
    "docs/DEPLOYMENT.md": re.compile(r"/(srv|var/lib)/estacion(?![-\w])"),
}

_PY_DIRS = ("estacion", "scripts")
# Root-level Python entrypoints (e.g. estacion_server.py) ship in the checkout
# and run via `python estacion_server.py`; a *.py glob at the root covers them
# (the shebang-line exemption keeps their interpreter line green).
_ROOT_PY = "*.py"
_MD_DIRS = ("docs", "estacion")
# Every root-level markdown file ships with a tag and renders on PyPI.
_ROOT_MD = "*.md"
# GitHub community files. Issue and config templates are YAML and are not
# scanned (see the docstring); only markdown under .github/ is.
_GITHUB_MD = ".github/**/*.md"
# Published GitHub Pages text assets (SVG is XML text; PNG is binary).
_SITE_TEXT = ("site/**/*.html", "site/**/*.svg")
# Non-markdown assets shipped inside the wheel.
_SHIPPED_ASSETS = (
    "estacion/data/*.json",
    "estacion/data/*.zone",
    "estacion/web/*.css",
    "estacion/web/*.svg",
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _targets(root: Path) -> list[Path]:
    """Every text asset this guard checks, de-duplicated, in a stable order."""
    files: list[Path] = []
    for d in _PY_DIRS:
        files.extend(sorted((root / d).rglob("*.py")))
    for d in _MD_DIRS:
        files.extend(sorted((root / d).rglob("*.md")))
    for pattern in (_ROOT_PY, _ROOT_MD, _GITHUB_MD, *_SITE_TEXT, *_SHIPPED_ASSETS):
        files.extend(sorted(root.glob(pattern)))
    seen: set[Path] = set()
    unique: list[Path] = []
    for f in files:
        if f not in seen:
            seen.add(f)
            unique.append(f)
    return unique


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
        try:
            content = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # A scanned text asset that is not UTF-8 cannot be verified, so fail
            # loudly instead of shipping it unchecked.
            bad.append(f"{rel}: not valid UTF-8 text, cannot be checked")
            continue
        for i, line in enumerate(content.splitlines(), 1):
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
    print("no absolute filesystem path literals in source, docs, site or shipped assets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

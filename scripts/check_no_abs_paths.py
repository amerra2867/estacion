#!/usr/bin/env python3
"""Guard: no absolute filesystem path literals in estacion/, scripts/, or docs/.

The package must be host-portable: code defaults resolve relative to the
package (estacion.paths.asset_path) or the working directory (data), never to
a build host's filesystem. Env overrides may accept user-provided absolute
values — this check only rejects LITERALS in source.

Exempt: shebang lines, URLs (http/https), docstring route examples that start
with a single slash for HTTP paths (e.g. "/health" — URL paths, not filesystem).
"""
from __future__ import annotations

import re
from pathlib import Path

# Alternation form so this file never contains a matching literal itself.
_ABSOLUTE_PREFIX = re.compile(r"/(home|tmp|srv|opt|var|etc|usr|root)/")
_URL = re.compile(r"https?://")


def main() -> int:
    bad: list[str] = []
    for d in ("estacion", "scripts", "docs"):
        for f in sorted(Path(d).rglob("*.py")):
            if "__pycache__" in f.parts:
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if line.startswith("#!"):
                    continue  # shebang
                if _URL.search(line):
                    continue  # URLs exempt
                if "/example" in line:
                    continue  # ~/example exempt
                if _ABSOLUTE_PREFIX.search(line):
                    bad.append(f"{f}:{i}: {line.strip()[:100]}")
    if bad:
        print("absolute filesystem path literals found:")
        print("\n".join(bad))
        return 1
    print("no absolute filesystem path literals in estacion/, scripts/, or docs/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

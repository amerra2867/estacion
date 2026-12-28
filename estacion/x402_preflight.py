"""Preflight checks for the Estacion Base Sepolia x402 rehearsal."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

from estacion.shared_types import JsonDict

# Bound to wherever this module was imported from. That may be a partial copy (an
# exec-snapshot carries `src/` only), so it is NOT a reliable repo root -- see
# _resolve_repo_root(). Kept for import compatibility only.
REPO_ROOT = Path(__file__).resolve().parents[3]

_SOURCE_TREE_MARKERS: Final[tuple[str, ...]] = (".git", "pyproject.toml")


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _valid_evm_address(value: str) -> bool:
    return value.startswith("0x") and len(value) == 42 and all(c in "0123456789abcdefABCDEF" for c in value[2:])


def _is_source_tree(root: Path) -> bool:
    """True when `root` looks like a checkout: it carries git metadata or a build manifest."""
    return any((root / marker).exists() for marker in _SOURCE_TREE_MARKERS)


def _resolve_repo_root(start: Path | None = None, search_path: Sequence[str] | None = None) -> Path:
    """Locate the source tree this process runs against, not the partial copy it imported from.

    R2125615655: the body imports `multiaim_agents` from an exec-snapshot under
    ~/.multiaim/flock/exec-snapshots/<sha>/. A snapshot carries `src/` and nothing else -- no
    `.git`, no `pyproject.toml`, no `scripts/`. Resolving the repo root as
    `Path(__file__).resolve().parents[3]` therefore returned a directory that can *never*
    contain `scripts/estacion_server.py`, so the preflight reported that script permanently
    missing and emitted "Restore scripts/estacion_server.py" as an autonomous next step. The
    `makes_money` blocker was unfixable by anybody, including an operator who followed the
    printed instructions.

    Resolution is identity-based -- a checkout marker -- and never a search for the file under
    test, so this cannot degenerate into an always-True tautology. When no source tree can be
    found the origin is returned unchanged and the caller treats filesystem checks as
    unmeasurable (fail closed), not as passing.
    """
    origin = start if start is not None else Path(__file__).resolve().parents[3]
    for candidate in (origin, *origin.parents):
        if _is_source_tree(candidate):
            return candidate
    # A partial copy still names the tree it was cut from, via the interpreter's import path.
    weaker: Path | None = None
    entries = search_path if search_path is not None else sys.path
    for entry in entries:
        if not entry:
            continue
        resolved = Path(entry).resolve()
        for candidate in (resolved, *resolved.parents):
            if not _is_source_tree(candidate):
                continue
            if (candidate / "scripts").is_dir():
                return candidate
            weaker = weaker or candidate
    return weaker or origin


_EMPTY: Final[str] = ""  # sentinel: name every empty-string mask (T2 long-tail family)


def build_report(env: Mapping[str, str] | None = None, repo_root: Path | None = None) -> JsonDict:
    """Build the JSON-shaped x402 rehearsal readiness report."""
    env_map = env if env is not None else os.environ
    root = Path(repo_root) if repo_root is not None else _resolve_repo_root()
    root_is_source_tree = _is_source_tree(root)
    chain = env_map.get("ESTACION_CHAIN", "sepolia").strip().lower() or "sepolia"
    wallet = env_map.get("ESTACION_WALLET_ADDRESS", _EMPTY).strip()
    client_key = env_map.get("ESTACION_TEST_CLIENT_KEY", _EMPTY).strip()

    checks: JsonDict = {
        "chain_is_sepolia": chain == "sepolia",
        "wallet_address_set": bool(wallet),
        "wallet_address_valid": bool(wallet and _valid_evm_address(wallet)),
        "client_key_set": bool(client_key),
        "x402_sdk_available": _module_available("x402"),
        "eth_account_available": _module_available("eth_account"),
        "server_script_exists": (root / "scripts" / "estacion_server.py").exists(),
    }
    missing = [name for name, ok in checks.items() if not ok]
    return {
        "ready": not missing,
        "checks": checks,
        "missing": missing,
        "env": {
            "ESTACION_CHAIN": chain,
            "ESTACION_WALLET_ADDRESS": "<set>" if wallet else _EMPTY,
            "ESTACION_TEST_CLIENT_KEY": "<set>" if client_key else _EMPTY,
        },
        "next_steps": _next_steps(missing, root, root_is_source_tree),
        "repo_root": str(root),
        "repo_root_is_source_tree": root_is_source_tree,
    }


def _next_steps(missing: list[str], repo_root: Path, root_is_source_tree: bool) -> list[str]:
    steps: list[str] = []
    if "chain_is_sepolia" in missing:
        steps.append("Set ESTACION_CHAIN=sepolia for the testnet rehearsal.")
    if "wallet_address_set" in missing or "wallet_address_valid" in missing:
        steps.append("Set ESTACION_WALLET_ADDRESS to the funded Base Sepolia recipient address.")
    if "client_key_set" in missing:
        steps.append("Set ESTACION_TEST_CLIENT_KEY to a funded Base Sepolia client wallet private key.")
    if "x402_sdk_available" in missing:
        steps.append("Install the x402 Python SDK in the active environment.")
    if "eth_account_available" in missing:
        steps.append("Install eth-account in the active environment.")
    if "server_script_exists" in missing:
        if root_is_source_tree:
            steps.append("Restore scripts/estacion_server.py before running the rehearsal.")
        else:
            # Asking for a restore here sends the operator after a file that is already in the
            # repo: the probe is judging a partial copy, so the check is unmeasurable.
            steps.append(
                f"Preflight could not locate a source tree (judged {repo_root}); "
                "filesystem checks are unmeasurable until it runs from a checkout."
            )
    return steps


def render_text(report: JsonDict) -> str:
    """Render a human-readable x402 rehearsal readiness report."""
    lines = [f"Estacion x402 Sepolia rehearsal: {'ready' if report['ready'] else 'blocked'}"]
    root = report.get("repo_root")
    if root:
        lines.append(f"  judged  {root}")
    checks = report.get("checks", {})
    if not isinstance(checks, dict):
        checks = {}
    for name, ok in checks.items():
        marker = "ok" if ok else "missing"
        lines.append(f"  {marker:7} {name}")
    next_steps = report.get("next_steps", [])
    if not isinstance(next_steps, list):
        next_steps = []
    for step in next_steps:
        lines.append(f"  next:   {step}")
    return "\n".join(lines)


def render_json(report: JsonDict) -> str:
    """Render the x402 rehearsal readiness report as stable JSON."""
    return json.dumps(report, indent=2, sort_keys=True)

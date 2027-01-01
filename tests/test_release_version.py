"""Hermetic guard tying the four release-version facts together (issue #70).

A release moves `pyproject.toml`'s `[project].version`, the top
`## [X.Y.Z] - date` heading in `CHANGELOG.md`, the version refs in
`site/index.html` and the wheel filename in `docs/DEPLOYMENT.md` in lockstep.
Nothing tied them together before: while reviewing PR #69 (v0.2.7) the
deployment doc kept a `0.2.6` wheel literal and no test noticed.

Contracts:
  * release shape (top level-2 heading is `## [X.Y.Z]`): the pyproject version,
    that heading, every `vX.Y.Z` token in the site and every pinned wheel
    literal in the docs must all name the same version;
  * pre-release shape (top section is `## [Unreleased]`): only pyproject and
    the site are compared — released headings below are history and the docs
    wheel check is a release-time concern.

All parsing is text-only, so the file is hermetic: no server, no network, no
package import, no filesystem writes.
"""
from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
CHANGELOG = ROOT / "CHANGELOG.md"
SITE = ROOT / "site" / "index.html"
DEPLOYMENT = ROOT / "docs" / "DEPLOYMENT.md"

# A three-part version token, optionally prefixed with `v`. The lookarounds
# keep IP-like literals (e.g. 127.0.0.1) out of the site sweep: `127.0.0`
# would otherwise match the first three components.
_VERSION_TOKEN = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])", re.IGNORECASE)
_RELEASE_HEADING = re.compile(r"^## \[(\d+\.\d+\.\d+)\](?:\s+-\s+\d{4}-\d{2}-\d{2})?\s*$")
_PINNED_WHEEL = re.compile(r"estacion_bar-v?(\d+\.\d+\.\d+)-[^\s`]*?\.whl")

# A claim about the CURRENT release in prose (e.g. "current release 0.2.7").
# Historical mentions ("0.2.2 is the first PyPI release") are not claims about
# the current release, so they are deliberately out of scope.
_CURRENT_RELEASE_REF = re.compile(r"current release[:\s]+v?(\d+\.\d+\.\d+)", re.IGNORECASE)


def _pyproject_version(text: str) -> str:
    return tomllib.loads(text)["project"]["version"]


def _top_section_heading(text: str) -> str | None:
    """First level-2 ATX heading outside fenced code blocks, verbatim."""
    fence = None
    for line in text.splitlines():
        marker = line.strip()[:3]
        if marker in ("```", "~~~"):
            if fence is None:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence is not None:
            continue
        if re.match(r"^##\s+\S", line):
            return line.strip()
    return None


def _site_versions(text: str) -> set[str]:
    return set(_VERSION_TOKEN.findall(text))


def _pinned_wheel_versions(text: str) -> set[str]:
    return set(_PINNED_WHEEL.findall(text))


def version_problems(pyproject: str, changelog: str, site: str, deployment: str) -> list[str]:
    """Version inconsistencies as human-readable strings; empty means green."""
    version = _pyproject_version(pyproject)
    problems = []

    site_versions = _site_versions(site)
    if version not in site_versions:
        problems.append(f"site/index.html never names the current version {version}")
    stray = site_versions - {version}
    if stray:
        problems.append("site/index.html pins other release versions: " + ", ".join(sorted(stray)))

    for claim in _CURRENT_RELEASE_REF.findall(deployment):
        if claim != version:
            problems.append(
                f"docs/DEPLOYMENT.md claims current release {claim} but pyproject.toml declares {version}"
            )

    heading = _top_section_heading(changelog)
    release = _RELEASE_HEADING.match(heading or "")
    if release is None:
        # Pre-release shape: pyproject/site and the docs current-release claim
        # were checked above; the release-heading and pinned-wheel checks are
        # release-shape-only. Released sections below are immutable history.
        return problems
    if release.group(1) != version:
        problems.append(f"CHANGELOG top heading is [{release.group(1)}] but pyproject.toml declares {version}")

    stale_wheels = _pinned_wheel_versions(deployment) - {version}
    if stale_wheels:
        problems.append("docs/DEPLOYMENT.md pins wheel(s) for another version: " + ", ".join(sorted(stale_wheels)))
    return problems


def _shift_patch(version: str, delta: int) -> str:
    major, minor, patch = version.split(".")
    return f"{major}.{minor}.{int(patch) + delta}"


def _release_changelog(version: str) -> str:
    return (
        "# Changelog\n\n"
        "Format: Keep a Changelog.\n\n"
        f"## [{version}] - 2027-01-01\n\n"
        "### Added\n\n"
        "- A release (#70).\n"
    )


def _unreleased_changelog() -> str:
    return "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Work in progress (#70).\n"


class TestReleaseVersionRepo(unittest.TestCase):
    """The tree under test must be consistent in whatever shape it is in."""

    def test_repo_is_consistent(self):
        problems = version_problems(
            PYPROJECT.read_text(encoding="utf-8"),
            CHANGELOG.read_text(encoding="utf-8"),
            SITE.read_text(encoding="utf-8"),
            DEPLOYMENT.read_text(encoding="utf-8"),
        )
        self.assertEqual(problems, [], "\n".join(problems))


class TestReleaseVersionMutants(unittest.TestCase):
    """The guard keeps its teeth and its pre-release tolerance in CI (#70).

    Planted mutants use deterministic fixtures rather than the tree's own
    files, so a drift in the real repo cannot mask or mimic a planted case.
    """

    @classmethod
    def setUpClass(cls):
        cls.version = _pyproject_version(PYPROJECT.read_text(encoding="utf-8"))
        cls.previous = _shift_patch(cls.version, -1)
        cls.bumped = _shift_patch(cls.version, 1)
        cls.pyproject = f'[project]\nname = "estacion-bar"\nversion = "{cls.version}"\n'
        cls.site = (
            f"<p>wheel v{cls.version}</p>\n"
            f"<code>estacion_bar-{cls.version}-py3-none-any.whl</code>\n"
            "<!-- the loopback literal below must not count as a release -->\n"
            "<code>curl http://127.0.0.1:8186/health</code>\n"
        )
        cls.deployment = "WHEEL=estacion_bar-<version>-py3-none-any.whl   # published wheel\n"
        cls.release = _release_changelog(cls.version)
        cls.unreleased = _unreleased_changelog()

    def _check(self, **overrides):
        texts = {
            "pyproject": self.pyproject,
            "changelog": self.release,
            "site": self.site,
            "deployment": self.deployment,
        }
        texts.update(overrides)
        return version_problems(**texts)

    def test_release_shape_is_green(self):
        self.assertEqual(self._check(), [])

    def test_current_version_wheel_literal_is_allowed(self):
        docs = f"WHEEL=estacion_bar-{self.version}-py3-none-any.whl\n"
        self.assertEqual(self._check(deployment=docs), [])

    def test_pyproject_version_mismatch_is_caught(self):
        mutant = self.pyproject.replace(f'version = "{self.version}"', f'version = "{self.bumped}"', 1)
        problems = self._check(pyproject=mutant)
        self.assertTrue(any("CHANGELOG top heading" in p for p in problems), problems)

    def test_stale_site_version_is_caught(self):
        mutant = self.site.replace(self.version, self.previous)
        problems = self._check(site=mutant)
        self.assertTrue(any("site/index.html" in p for p in problems), problems)

    def test_stale_docs_wheel_is_caught(self):
        mutant = self.deployment.replace(
            "estacion_bar-<version>-py3-none-any.whl",
            f"estacion_bar-{self.previous}-py3-none-any.whl",
            1,
        )
        problems = self._check(deployment=mutant)
        self.assertTrue(any("docs/DEPLOYMENT.md" in p for p in problems), problems)

    def test_stale_docs_current_release_claim_is_caught(self):
        docs = f"Install from PyPI (published as estacion-bar, current release {self.previous}):\n"
        problems = self._check(deployment=docs)
        self.assertTrue(any("claims current release" in p for p in problems), problems)

    def test_stale_docs_current_release_claim_is_caught_in_unreleased_shape(self):
        docs = f"Install from PyPI (published as estacion-bar, current release {self.previous}):\n"
        problems = self._check(changelog=self.unreleased, deployment=docs)
        self.assertTrue(any("claims current release" in p for p in problems), problems)

    def test_unreleased_shape_skips_release_and_pinned_wheel_checks(self):
        stale_docs = self.deployment.replace(
            "estacion_bar-<version>-py3-none-any.whl",
            f"estacion_bar-{self.previous}-py3-none-any.whl",
            1,
        )
        problems = self._check(changelog=self.unreleased, deployment=stale_docs)
        self.assertEqual(problems, [], problems)

    def test_unreleased_shape_still_requires_site_agreement(self):
        problems = self._check(
            changelog=self.unreleased,
            site=self.site.replace(self.version, self.previous),
        )
        self.assertTrue(any("site/index.html" in p for p in problems), problems)

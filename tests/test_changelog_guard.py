"""Hermetic guard for CHANGELOG.md structure (issue #52).

The repo declares Keep a Changelog as its format, but nothing checked it: two
`## [Unreleased]` sections reached `main` after #43/#44 merged without a rebase
(#48). This test locks the three properties a release PR depends on:

- exactly one `## [Unreleased]` section;
- it is the first section after the preamble, above every released version;
- its subsections are recognised Keep a Changelog headings, each at most once,
  in canonical order.

Released sections are immutable history and are deliberately not order-checked:
`## [0.2.4]` predates this guard and lists `Fixed` before `Changed`, and
`## [0.1.0]` carries a `Known gaps` heading. The guard checks the single
`## [Unreleased]` block that the next release renames.
"""
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E401,F401  (temp data dir before any import needs it)

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"

# Keep a Changelog subsection order.
SECTION_ORDER = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
UNRELEASED = "## [Unreleased]"


def section_positions(text: str):
    """[(level, title, line_number)] for every ATX heading, 1-based lines."""
    out = []
    for i, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^(#{2,3})\s+(.*)\s*$", line)
        if m:
            out.append((len(m.group(1)), m.group(2).strip(), i))
    return out


def unreleased_block(text: str) -> str:
    """The text of the first `## [Unreleased]` section (up to the next `## `)."""
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == UNRELEASED)
    except StopIteration:
        return ""
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^##\s+\S", lines[i]):
            end = i
            break
    return "\n".join(lines[start:end])


def changelog_violations(text: str) -> list:
    """Structure violations as human-readable strings; empty list means clean."""
    problems = []
    positions = section_positions(text)
    h2 = [(title, line) for level, title, line in positions if level == 2]
    unreleased = [(title, line) for title, line in h2 if title.strip() == "[Unreleased]"]

    if len(unreleased) > 1:
        problems.append(
            f"multiple {UNRELEASED} sections (lines "
            + ", ".join(str(line) for _, line in unreleased)
            + "): append under the single top section instead of adding one"
        )
    if not unreleased:
        problems.append(f"missing {UNRELEASED} section")
    elif h2 and h2[0][0].strip() != "[Unreleased]":
        problems.append(
            f"{UNRELEASED} must be the first section after the preamble "
            f"(found `## {h2[0][0]}` at line {h2[0][1]} above it)"
        )

    block = unreleased_block(text)
    subs = [title for level, title, _ in section_positions(block) if level == 3]
    for name in subs:
        if name not in SECTION_ORDER:
            problems.append(f"unknown subsection `### {name}` in {UNRELEASED}")
    seen = [n for n in subs if subs.count(n) > 1]
    for name in sorted(set(seen)):
        problems.append(f"duplicate subsection `### {name}` in {UNRELEASED}")
    known = [n for n in subs if n in SECTION_ORDER]
    if known != sorted(known, key=SECTION_ORDER.index):
        problems.append(
            f"{UNRELEASED} subsections out of Keep a Changelog order: "
            + " then ".join(known)
            + " (expected "
            + " then ".join(sorted(known, key=SECTION_ORDER.index))
            + ")"
        )
    return problems


class TestChangelogStructure(unittest.TestCase):
    def test_repo_changelog_is_clean(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        self.assertEqual(changelog_violations(text), [], "CHANGELOG.md structure drifted")

    def test_single_unreleased_and_first_section(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        titles = [t for lvl, t, _ in section_positions(text) if lvl == 2]
        self.assertEqual(titles.count("[Unreleased]"), 1)
        self.assertEqual(titles[0], "[Unreleased]")

    def test_contributing_documents_the_rules(self):
        """The documented rule must match what this test enforces."""
        text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        flat = " ".join(text.split())
        self.assertIn("single top `## [Unreleased]`", flat)
        self.assertIn("never add a second one", flat)
        expected = ", ".join(f"`### {name}`" for name in SECTION_ORDER)
        self.assertIn(expected, flat, "CONTRIBUTING.md does not list " + expected)

    def test_unreleased_subsections_recognised_and_ordered(self):
        subs = [t for lvl, t, _ in section_positions(unreleased_block(
            CHANGELOG.read_text(encoding="utf-8"))) if lvl == 3]
        self.assertTrue(subs, "the [Unreleased] section carries no subsection")
        self.assertTrue(set(subs) <= set(SECTION_ORDER), subs)
        self.assertEqual(subs, sorted(subs, key=SECTION_ORDER.index))


class TestGuardDetectsDrift(unittest.TestCase):
    """Planted fixtures: each defect must produce its violation, not pass."""

    CLEAN = (
        "# Changelog\n\nFormat: Keep a Changelog.\n\n"
        "## [Unreleased]\n\n### Added\n\n- New thing (#1).\n\n"
        "### Fixed\n\n- Old thing (#2).\n\n"
        "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First release.\n"
    )

    def test_clean_fixture_passes(self):
        self.assertEqual(changelog_violations(self.CLEAN), [])

    def test_second_unreleased_section_detected(self):
        text = self.CLEAN.replace(
            "## [0.1.0] - 2026-01-01",
            "## [Unreleased]\n\n### Changed\n\n- Late entry (#3).\n\n"
            "## [0.1.0] - 2026-01-01",
        )
        problems = changelog_violations(text)
        self.assertTrue(any("multiple" in p and "[Unreleased]" in p for p in problems), problems)

    def test_unreleased_below_a_release_detected(self):
        # Released section first, Unreleased last.
        text = (
            "# Changelog\n\nFormat: Keep a Changelog.\n\n"
            "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First release.\n\n"
            "## [Unreleased]\n\n### Added\n\n- New thing (#1).\n"
        )
        problems = changelog_violations(text)
        self.assertTrue(any("must be the first section" in p for p in problems), problems)

    def test_out_of_order_subsections_detected(self):
        text = self.CLEAN.replace(
            "### Added\n\n- New thing (#1).\n\n### Fixed\n\n- Old thing (#2).\n",
            "### Fixed\n\n- Old thing (#2).\n\n### Changed\n\n- Tweak (#3).\n",
        )
        problems = changelog_violations(text)
        self.assertTrue(any("out of Keep a Changelog order" in p for p in problems), problems)

    def test_unknown_and_duplicate_subsections_detected(self):
        text = self.CLEAN.replace(
            "### Added\n\n- New thing (#1).\n\n",
            "### Fixed\n\n- Old thing (#2).\n\n### Bugfixes\n\n- Typo (#4).\n",
        )
        problems = changelog_violations(text)
        self.assertTrue(any("unknown subsection" in p for p in problems), problems)
        self.assertTrue(any("duplicate subsection" in p for p in problems), problems)

    def test_missing_unreleased_detected(self):
        text = "# Changelog\n\n## [0.1.0] - 2026-01-01\n\n### Added\n\n- First.\n"
        problems = changelog_violations(text)
        self.assertTrue(any("missing" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()

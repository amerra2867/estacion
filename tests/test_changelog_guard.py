"""Hermetic guard for CHANGELOG.md structure (issue #52).

The repo declares Keep a Changelog as its format, but nothing checked it: two
`## [Unreleased]` sections reached `main` after #43/#44 merged without a rebase
(#48). This test locks the properties a release PR depends on:

- at most one `## [Unreleased]` section, and when it exists it is the first
  section after the preamble, above every released version;
- its subsections, when it has any, are recognised Keep a Changelog headings,
  each used at most once, in canonical order;
- every `## ` and `### ` heading is separated from the content above it by a
  blank line (issue #63) — the separator a conflict resolution dropped at the
  #60 release boundary, which CommonMark renders without complaint.

An absent or empty `[Unreleased]` is legal: release commits (`3e5049d` v0.2.4,
`8ed8352` v0.2.3) rename `## [Unreleased]` to `## [X.Y.Z] - date` without
leaving a placeholder, so the tree right after a release must stay green; the
next contributor to add an entry re-creates the section. Released sections are
immutable history and are not order-checked (`## [0.2.4]` lists `Fixed` before
`Changed`, `## [0.1.0]` carries a `Known gaps` heading).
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
    """[(level, title, line_number)] for ATX headings outside fenced code blocks."""
    out = []
    fence = None
    for i, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        marker = stripped[:3]
        if marker in ("```", "~~~"):
            # Open a fence; close it only when it matches the opening fence.
            if fence is None:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence is not None:
            continue
        m = re.match(r"^(#{2,3})\s+(.*)\s*$", line)
        if m:
            out.append((len(m.group(1)), m.group(2).strip(), i))
    return out


def unreleased_block(text: str) -> str:
    """The text of the first `## [Unreleased]` section, fence-aware.

    The section end comes from the same fence-aware heading scan as the checks,
    so a `## ` line inside a fenced code block cannot cut the block short and
    hide the subsections that follow it.
    """
    lines = text.splitlines()
    level_two = [(line, title) for level, title, line in section_positions(text) if level == 2]
    start = next((line for line, title in level_two if title.strip() == "[Unreleased]"), None)
    if start is None:
        return ""
    following = [line for line, _ in level_two if line > start]
    end = (min(following) - 1) if following else len(lines)
    return "\n".join(lines[start - 1:end])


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
    if h2 and unreleased and h2[0][0].strip() != "[Unreleased]":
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

    # Separator rule (#63): a heading must not sit flush against the paragraph
    # above it. CommonMark renders `text\n## Heading` correctly (an ATX heading
    # interrupts a paragraph), so this is cosmetic — which is exactly why it
    # recurs after a conflict resolution unless it is checked. The exemption for
    # line 1 keeps a document that opens on a heading legal.
    lines = text.splitlines()
    for level, title, line in positions:
        if line > 1 and lines[line - 2].strip() != "":
            problems.append(
                f"`{'#' * level} {title}` at line {line} is missing a blank line "
                "before it (separate every heading from the content above it)"
            )
    return problems


class TestChangelogStructure(unittest.TestCase):
    def test_repo_changelog_is_clean(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        self.assertEqual(changelog_violations(text), [], "CHANGELOG.md structure drifted")

    def test_at_most_one_unreleased_and_it_is_first(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        titles = [ttl for lvl, ttl, _ in section_positions(text) if lvl == 2]
        self.assertLessEqual(titles.count("[Unreleased]"), 1)
        if "[Unreleased]" in titles:
            self.assertEqual(titles[0], "[Unreleased]")

    def test_contributing_documents_the_rules(self):
        """The documented rule must match what this test enforces."""
        text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        flat = " ".join(text.split())
        self.assertIn("single top `## [Unreleased]`", flat)
        self.assertIn("never add a second one", flat)
        self.assertIn("blank line before every", flat,
                      "CONTRIBUTING.md does not document the separator rule (#63)")
        expected = ", ".join(f"`### {name}`" for name in SECTION_ORDER)
        self.assertIn(expected, flat, "CONTRIBUTING.md does not list " + expected)

    def test_unreleased_subsections_recognised_and_ordered(self):
        subs = [ttl for lvl, ttl, _ in section_positions(unreleased_block(
            CHANGELOG.read_text(encoding="utf-8"))) if lvl == 3]
        # An empty [Unreleased] is legal right after a release; when entries
        # exist the headings must be known, unique and canonically ordered.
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

    def test_release_rename_without_placeholder_is_clean(self):
        """The guard must not turn a release commit red (v0.2.3/v0.2.4 shape)."""
        text = self.CLEAN.replace("## [Unreleased]", "## [0.2.0] - 2026-01-02")
        self.assertEqual(changelog_violations(text), [])

    def test_fresh_empty_unreleased_placeholder_is_clean(self):
        text = (
            "# Changelog\n\nFormat: Keep a Changelog.\n\n"
            "## [Unreleased]\n\n"
            "## [0.2.0] - 2026-01-02\n\n### Fixed\n\n- Shipped.\n"
        )
        self.assertEqual(changelog_violations(text), [])
        block = unreleased_block(text)
        self.assertEqual(block.strip(), UNRELEASED)
        self.assertEqual([ttl for lvl, ttl, _ in section_positions(block) if lvl == 3], [])

    def test_headings_inside_fenced_code_blocks_are_ignored(self):
        text = (
            "# Changelog\n\nFormat: Keep a Changelog.\n\n"
            "## [Unreleased]\n\n### Added\n\n- Thing (#1).\n\n"
            "  ```md\n  ## [Unreleased]\n\n  ### Fixed\n  ```\n\n"
            "~~~\n### Wildly Wrong\n~~~\n\n"
            "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First.\n"
        )
        self.assertEqual(changelog_violations(text), [])
        titles = [ttl for lvl, ttl, _ in section_positions(text) if lvl == 2]
        self.assertEqual(titles.count("[Unreleased]"), 1)

    def test_fenced_heading_does_not_cut_off_duplicate_check(self):
        """A `## ` line inside a fence must not end the [Unreleased] block."""
        text = (
            "# Changelog\n\nFormat: Keep a Changelog.\n\n"
            "## [Unreleased]\n\n"
            "### Fixed\n\n- Entry (#1).\n\n"
            "```md\n"
            "## [0.9.0] - 2026-01-01\n\n### Changed\n\n- Inside the fence.\n"
            "```\n\n"
            "### Fixed\n\n- Duplicate after the fence (#2).\n\n"
            "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First.\n"
        )
        problems = changelog_violations(text)
        self.assertTrue(any("duplicate subsection `### Fixed`" in pr for pr in problems), problems)

    def test_fenced_heading_does_not_cut_off_order_check(self):
        text = (
            "# Changelog\n\nFormat: Keep a Changelog.\n\n"
            "## [Unreleased]\n\n"
            "### Fixed\n\n- Entry (#1).\n\n"
            "```markdown\n"
            "## [0.9.0] - 2026-01-01\n\n### Added\n\n- Inside the fence.\n"
            "```\n\n"
            "### Changed\n\n- Out of order after the fence (#2).\n\n"
            "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First.\n"
        )
        problems = changelog_violations(text)
        self.assertTrue(any("out of Keep a Changelog order" in pr for pr in problems), problems)

    def test_level_two_heading_glued_to_paragraph_detected(self):
        """A `## ` heading flush against the line above is reported (#63)."""
        text = self.CLEAN.replace(
            "\n\n## [0.1.0] - 2026-01-01",
            "\n## [0.1.0] - 2026-01-01",
        )
        self.assertIn("\n- Old thing (#2).\n## [0.1.0]", text)
        problems = changelog_violations(text)
        self.assertTrue(
            any("missing a blank line" in pr and "[0.1.0]" in pr for pr in problems),
            problems,
        )

    def test_level_three_heading_glued_to_paragraph_detected(self):
        """The separator rule also covers `### ` subsection headings (#63)."""
        text = self.CLEAN.replace(
            "\n\n### Fixed\n\n- Old thing (#2).\n",
            "\n### Fixed\n\n- Old thing (#2).\n",
        )
        self.assertIn("\n- New thing (#1).\n### Fixed", text)
        problems = changelog_violations(text)
        self.assertTrue(
            any("missing a blank line" in pr and "### Fixed" in pr for pr in problems),
            problems,
        )


if __name__ == "__main__":
    unittest.main()

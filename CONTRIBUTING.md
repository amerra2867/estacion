# Contributing

## Development setup

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pre-commit install   # optional, runs ruff on changed files
```

## Before opening a PR

```sh
python3 -m ruff check .
python3 -m pytest -q
python3 -m build
python3 -m twine check dist/*
```

- Use conventional, imperative commit subjects.
- Add or update a test for any behaviour change.
- Update `CHANGELOG.md` under `Unreleased` for behaviour changes (docs-only
  fixes need no changelog entry). Append under the single top `## [Unreleased]`
  section — never add a second one; rebase on `main` instead. Inside that
  section use only the Keep a Changelog subsection headings, each at most once
  and in this order: `### Added`, `### Changed`, `### Deprecated`,
  `### Removed`, `### Fixed`, `### Security` (`tests/test_changelog_guard.py`
  enforces both rules; released sections are history and are not reordered). If
  a release commit left no `## [Unreleased]` section, re-create it as the single
  top section when you add the first entry. The guard also requires a blank line
  before every `##` and `###` heading, so a heading never sits flush against the
  paragraph above it.
- Keep changes focused; one concern per PR; do not mix refactors with
  behaviour changes. Rebase on `main` before opening a PR.
- Never commit `data/`, credentials, API keys, cookies, tokens, or live logs;
  do not print secrets from environment or identity files.
- Do not touch the live office deployment from this repository; this repo is
  the portable source that is evolved and released.
- Read `AGENTS.md` for repo-specific contracts (two-hop ticket page, honest
  x402 404, no truncation, 8 KiB cap, constant-time compares, office lore names).
- Documentation lives in `README.md`, `AGENTS.md`, `CONTRIBUTING.md`,
  `CHANGELOG.md`, and `docs/` (`ARCHITECTURE.md`, `ENDPOINTS.md`,
  `CONFIG.md`, `DEPLOYMENT.md`, `ORIGIN.md`, `LORE-MAPPING.md`). Keep env-var
  and endpoint docs in sync with `estacion/paths.py`, `estacion/config.py`,
  and `estacion/server.py`.

## Reporting issues

Open an issue with the command you ran, expected vs actual behaviour, and
Python version. For security reports, do not open a public issue with exploit
details; contact the maintainers privately.

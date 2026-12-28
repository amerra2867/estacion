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
- Update `CHANGELOG.md` under `Unreleased`.
- Keep changes focused; do not mix refactors with behaviour changes.
- Never commit `data/`, credentials, or live state.
- Read `AGENTS.md` for repo-specific contracts (ticket page, honest x402 404,
  no truncation, office lore names).

## Reporting issues

Open an issue with the command you ran, expected vs actual behaviour, and
Python version. For security reports, do not open a public issue with exploit
details; contact the maintainers privately.

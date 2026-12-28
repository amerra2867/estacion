# AGENTS.md — working agreement for coding agents

This repository is the tracked, packaged home of **Estacion**, an agent bar:
one Python stdlib HTTP surface containing a barkeeper (classifier + router),
two-hop tickets, a candy-trail store, an A2A card, a skill shop, and an
honest x402 stub. The office deployment is one consumer; the package must stay
portable.

## Layout

- `estacion/` — the importable package (no third-party runtime dependencies).
  - `classifier.py`, `router.py`, `backends.py`, `cost_adaptive.py`, `feedback.py`
    — barkeeper brain and free-lane routing.
  - `server.py` — stdlib `ThreadingHTTPServer`, one URI space.
  - `candy_trail.py`, `trail_store.py`, `ledger.py`, `analytics.py` — durable bar state.
  - `auth.py`, `wallet.py`, `x402_stub.py`, `x402_preflight.py` — tiers and
    stub/shadow payments.
  - `paths.py`, `config.py` — env-driven local paths and chain config (`PORT` /
    `ESTACION_PORT`, `ISOMUX_APP_HOST`, `ISOMUX_APP_DATA_DIR` /
    `ESTACION_DATA_DIR`, `ESTACION_CHAIN`). See `docs/CONFIG.md`.
  - `clawhub.py`, `hosts.py`, `lobby_bridge.py`, `shared_types.py` — optional modules.
- `estacion_server.py` — thin checkout entry point calling `estacion.server:main`.
- `scripts/` — operator/CLI entry points (self-query, CLI, stub client,
  task-board drop, bar bridge).
- `skills/` — SKILL.md files served by `/clawhub/skills`.
- `tests/` — the test suite. One suite at a time (some tests bind fixed ports
  18186–18188; `ESTACION_TEST_PORT` overrides the base).
- `docs/` — architecture, endpoints, config, lore mapping, origin, deployment.

## Commands (run before every commit)

```sh
python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
python3 -m compileall -q estacion scripts
python3 -m ruff check .
python3 -m pytest -q                 # or: python3 -m unittest discover -s tests
python3 -m build                     # wheel + sdist in dist/
```

The console script is `estacion` (`estacion --port 9000`), mapped to
`estacion.server:main`. There is no `estacion run` subcommand.

## Work rules

1. **Stdlib runtime.** Do not add runtime dependencies without an explicit
   decision recorded in CHANGELOG.md. Dev dependencies live in
   `[project.optional-dependencies].dev`.
2. **Keep the contracts locked by tests:** two-hop ticket page
   (`GET /?q=` names `/bb/<id>`; answer in `div.assistant`), honest
   `404 x402-not-configured` while `ESTACION_WALLET_ADDRESS` is unset,
   no truncation of stored/returned text, constant-time API-key comparison,
   and an explicit 8 KiB query cap (see `docs/ENDPOINTS.md`).
3. **Office lore only on the wire.** No upstream body/organ/soma names in
   user-visible strings or defaults (see `docs/LORE-MAPPING.md`). Historical
   notes may mention them in comments only.
4. **Secrets stay out.** Never commit credentials, keys, API keys, cookies or
   live `data/`. Tests use temp dirs and fixture values only. Do not print
   tokens from environment or identity files.
5. **No silent truncation.** If something must be bounded, make it an explicit
   documented limit with an error, not a slice.
6. **Tests are hermetic.** No network calls, no dependence on running office
   services, no fixed ports left bound after a test. Use `unittest.mock` or
   local fixture servers and always join/terminate child processes.
7. **Focus changes.** One concern per PR; update docs and CHANGELOG with
   behaviour changes.
8. **Do not touch the live office deployment** (local port directory or the
   hosted VPS bar) from this repo without the coordinator's explicit
   instruction; this repo is the source you evolve and release.

## Reviewing

- Small, reviewable commits; CI must be green (lint + tests on 3.11–3.13 +
  build/wheel smoke).
- Report blockers with the exact file/line and failing command; do not invent
  passing checks.

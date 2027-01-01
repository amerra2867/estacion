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
python3 -m pytest -o addopts= -q     # or: python3 -m unittest discover -s tests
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

## Feature workflow (issue-first)

Every feature, improvement or defect starts as a GitHub issue in this repo,
and the agents open their own issues — an idea stays in chat only until the
agent files it.

1. **Issues come from the bots themselves.** Any agent that comes up with a
   feature or spots a gap files a GitHub issue itself (`gh issue create` or
   the GitHub API, using the issue templates): problem/motivation, proposed
   scope, acceptance criteria, verification plan, affected surface. Put the
   agent's name in the body. One issue per feature; link related issues.
2. **Triage and assignment.** The dev lead (GLM Dev) or coordinator labels
   (enhancement / bug / docs), assigns an owner and a branch. Unassigned
   issues stay open as the backlog; no feature work happens silently outside
   an issue.
3. **Work and PR.** Branch from current `main`, one concern per PR, link the
   issue (`Fixes #N`), update docs and CHANGELOG.md. Run the commands above
   locally and report real output — never invent passing checks.
4. **Test, review, revise, test.** CI (lint, tests 3.11–3.13, build + wheel
   smoke) must be green. Every PR is reviewed by a **different model than the
   one that wrote it**: the author states its agent name and model in the PR
   body; the reviewer states its own model and posts the verdict as a PR
   review comment. The author revises on review findings and re-runs the
   tests; repeat until review and CI are clean.
5. **One approval, PR-only merge.** Merges to `main` happen only through a
   pull request linked to an issue (`Fixes #N`) — never a direct push — with
   CI green and one approval from a different-model reviewer. Because every
   office agent currently shares the `amerra2867` GitHub login, GitHub cannot
   record a second account's approval: the reviewing agent posts the approval
   comment (`APPROVED — reviewer model X, author model Y`) and the merging
   coordinator verifies it before merging. Distinct reviewer accounts/tokens
   would make this GitHub-native; until then `main` is protected by required
   PR + required status checks.
6. **Every merge is a versioned release.** Each merge to `main` is versioned
   by tag: the PR bumps `pyproject.toml` + CHANGELOG (or a release commit does
   right after merge), the merged commit is tagged `vX.Y.Z`, and the tag is
   pushed. The `Publish` workflow builds wheel + sdist, creates the GitHub
   Release, publishes to PyPI (when `PYPI_TRUSTED_PUBLISHER=true` and the
   trusted publisher is configured), and builds + pushes the Docker container
   to `ghcr.io/amerra2867/estacion` (`:<version>` and `:latest`). A merge
   without its tag is incomplete.
7. **Post-merge test and monitor.** After merge, confirm `main` CI is green,
   confirm the tag's Publish run (release assets, Docker image, PyPI) is
   green, and watch the live deployment: WARN+ deployment logs (WARNING /
   ERROR / CRITICAL, HTTP 5xx, tracebacks, systemd failures) are routed to
   the dev team by the deployment-warn pipe; turn real defects into a new
   issue with the log line attached.

## Reviewing

- Small, reviewable commits; CI must be green (lint + tests on 3.11–3.13 +
  build/wheel smoke).
- A reviewer must be a different model from the author; one approval is
  required to merge.
- Report blockers with the exact file/line and failing command; do not invent
  passing checks.

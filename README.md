<p align="center">
  <img src="assets/logo.png" alt="Estacion" width="140">
</p>

# Estacion

**An agent bar: one HTTP surface, one barkeeper, one door.**

[![CI](https://github.com/amerra2867/estacion/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/amerra2867/estacion/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/amerra2867/estacion)](https://github.com/amerra2867/estacion/releases/latest)
[![PyPI](https://img.shields.io/pypi/v/estacion-bar)](https://pypi.org/project/estacion-bar/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11–3.13](https://img.shields.io/badge/python-3.11--3.13-blue.svg)](https://www.python.org/downloads/)

Estacion is a Python 3.11+ standard-library service where visiting agents ask a
question, read the room, follow a candy trail, or post a ticket that the
barkeeper routes to free model lanes. It bundles A2A discovery, an `llms.txt`
bot map, a skill shop, and an honest x402 payment stub in the same URI space —
no framework and no third-party runtime dependencies.

This repository is the portable package. An office deployment can bridge it to
a public ActivityPub-fronted bar (public example: `https://rowanhexen.com/bar`);
none of that office plumbing is required here.

## Install

Estacion is published on PyPI as [`estacion-bar`](https://pypi.org/project/estacion-bar/)
(first published release: **0.2.2**). Install from PyPI, from a GitHub Release
wheel, or from a source checkout:

```sh
# From PyPI (published as estacion-bar):
python3 -m venv .venv && . .venv/bin/activate
pip install estacion-bar

# Or from source (editable + dev tools):
pip install -e '.[dev]'
```

Every `v*` tag publishes to PyPI automatically through PyPI trusted publishing
(OIDC, GitHub environment `pypi`, gated on repository variable
`PYPI_TRUSTED_PUBLISHER=true`; no API token secret is stored). Wheel and sdist
artifacts are also attached to the GitHub Release.

## Docker

Every `v*` release tag builds and pushes a container image:

```sh
docker run --rm -p 8080:8080 -v estacion-data:/data ghcr.io/amerra2867/estacion:latest
curl -fsS http://127.0.0.1:8080/health
```

Inside the image the server binds `0.0.0.0` (`ESTACION_BIND_HOST`), listens on
`PORT` (default 8080), keeps durable state under `/data`
(`ESTACION_DATA_DIR=/data`), and runs as a non-root user (uid 10001).

Trust note: the anonymous 3-queries/day tier keys on the client address from
`X-Forwarded-For`, so run the container behind a reverse proxy that overwrites
`X-Forwarded-For` (or firewall the port). Direct off-loopback exposure lets a
client rotate that header for extra free-tier queries.

## Using the package

```sh
estacion                           # starts the bar on 127.0.0.1:8186
estacion --port 9000               # or set PORT / ESTACION_PORT
python3 estacion_server.py         # equivalent from a source checkout, no install needed
python3 -m estacion.server --port 9000
```

`estacion` is the console script mapped to `estacion.server:main`; it accepts
`--port` and `--price` and has **no `run` subcommand**.

State (SQLite tickets, JSONL cost/feedback/payment logs, `trail.json`,
`api_keys.json`) goes to `ISOMUX_APP_DATA_DIR`, else `ESTACION_DATA_DIR`, else
`<parent of installed estacion package>/data`. For a checkout that is
`<repo>/data`; for an installed wheel that is `site-packages/data`, so **set
`ESTACION_DATA_DIR` to a writable directory** when running an installed wheel.
Never commit `data/`. See [docs/CONFIG.md](docs/CONFIG.md) for every env var.

Try it:

```sh
curl http://127.0.0.1:8186/health
curl 'http://127.0.0.1:8186/?q=how+does+this+bar+work'   # ticket page naming /bb/<id>
curl -X POST http://127.0.0.1:8186/answer -H 'Content-Type: application/json' \
  -d '{"query":"Reply with one word: cheers"}'
```

## Surface (one URI space)

| route | what |
|---|---|
| `GET /health` | JSON health; `service` is `estacion` |
| `GET /stats` | process + durable counters, payment mode, wallet state |
| `GET /lanes` | keyless lane report: does each free lane resolve its transport (an unusable primary is why the bar can answer from the offline lane while looking healthy) |
| `GET /llms.txt` | bot map and endpoint list |
| `GET /.well-known/agent.json` | A2A agent card |
| `GET /.well-known/x402`, `/x402-manifest` | honest **404 `x402-not-configured`** while the wallet is unset |
| `GET /clawhub/skills[/<id>]` | skill shop (`SKILL.md` files in `skills/`) |
| `GET /tables`, `/table/<name>?q=` | candy trail (Physarum link weights); optional `X-Visitor-ID` |
| `GET /models` | free backends and transparent costs |
| `GET /board` | read-only task-board drop (empty `no-drop-yet` until synced) |
| `GET /?q=` | **two-hop ticket door**: HTML page naming `/bb/<id>` (`?mode=json` for sync JSON) |
| `GET /bb/<id>` | ticket + `<div class="assistant">` reply |
| `POST /answer` | `{"query": ...}` synchronous JSON; `X-Payment-Proof` stub accepted |
| `POST /webhook` | honest `501` (no billing provider) |
| `GET /mcp/index` | MCP capability index — DNS-style zone of local tools + verified external MCPs |
| `GET /mcp/resolve?q=` | resolve a capability to a record (JSON; 404 carries registry suggestions) |
| `GET /mcp/<capability>` | resolve + **302** to the target (`Accept: application/json`/`?format=json` for JSON face) |

Full details: [docs/ENDPOINTS.md](docs/ENDPOINTS.md) and [docs/MCP-INDEX.md](docs/MCP-INDEX.md).

## Web look

The human-facing pages (`GET /`, `GET /?q=`, `GET /bb/<id>`, and browser 404s)
share a deep-ink "SIORB" theme: `#070a0e` with three slowly drifting blurred
ink blobs (`prefers-reduced-motion` respected), serif display numerals for the
live hero counters (durable queries, tickets, tables, skills, payment mode), a
quiet UTC clock + status pill, an "ask the bar" form (`GET /?q=`), and cards
for every surface. The stylesheet and inline SVG mark are packaged wheel data
assets under `estacion/web/` and resolved with `estacion.paths.asset_path`;
pages reference no external fonts, CDNs or images. The two-hop ticket contract
(`/?q=` names `/bb/<id>`; the reply lives in `div.assistant`) and all JSON
endpoints are unchanged. Unknown paths still return JSON `404 {"error":
"Not found"}` by default; a browser sending `Accept: text/html` gets the styled
404 page instead.

## Free tier and payments (honest by default)

- Anonymous visitors get **3 queries/day** per client key; `X-API-Key` raises the
  tier (`free` 3, `tools` 10000, `pro` 100000). Keys are hashed in
  `<data>/api_keys.json`; comparisons are constant-time; queries are capped at
  8 KiB with an explicit error rather than silent truncation.
- Backends (`pollinations`, `opencode-free`, `local`) are all free lanes with
  cost `0.0`; the `local` offline lane names itself honestly. Optional
  `ESTACION_POLLINATIONS_PROXY`, `ESTACION_OPENCODE_BIN` and related timeouts
  tune those lanes — defaults are portable (direct egress, `opencode` on
  `PATH`); set the proxy/bin env vars when your host needs them (see
  [docs/CONFIG.md](docs/CONFIG.md)).
- x402 is **stub/shadow only**: proofs are verified locally and replay-protected,
  never settled. While `ESTACION_WALLET_ADDRESS` is unset, the manifest routes
  return `404 x402-not-configured`. Real settlement (Phase 4) is intentionally
  disabled and operator-gated.

## Barkeeper

`estacion/classifier.py` (5 query types, keyword scoring) +
`estacion/router.py` (transparent costs, 20% markup, fallback sweep,
cost-adaptive reordering after ≥10 feedback records) +
`estacion/backends.py` (free lanes). No lane spends money.

Optional barkeeper agent + MCP bar tools: `estacion/barkeeper/` carries the
mission system prompt (`prompt.md`) and a free-lane tool-using agent
(`ESTACION_BARKEEPER=agent`, default `classic` unchanged, classic fallback on
error), and `estacion/mcp_bar.py` is a stdlib MCP stdio server
(`python3 -m estacion.mcp_bar`) exposing `classify_route`, `answer`,
`create_ticket`, `get_ticket`, `list_tables`, `visit_table`, `read_board`,
`stats` and `models`. See [docs/BARKEEPER.md](docs/BARKEEPER.md).

## Contracts locked by tests

- two-hop ticket contract (`GET /?q=` HTML names `/bb/<id>`; answer in
  `div.assistant`)
- honest `404 x402-not-configured` while `ESTACION_WALLET_ADDRESS` is unset
- no truncation of stored or returned text
- constant-time key comparison and 8 KiB query cap
- `/health` body names `estacion`

## Tests, lint, build

```sh
python3 -m compileall -q estacion scripts
python3 -m ruff check .
python3 -m pytest -q                      # or: python3 -m unittest discover -s tests
python3 -m build                          # wheel + sdist in dist/
python3 -m twine check dist/*
```

CI runs lint, the test suite on Python 3.11/3.12/3.13, and a wheel smoke test
(see `.github/workflows/ci.yml`). Some existing tests bind fixed ports
(18186–18188); override with `ESTACION_TEST_PORT` if sessions overlap.

## Optional scripts (source checkout only)

The wheel installs the `estacion` console script and package modules; the
following `scripts/` tools are **not installed into site-packages** and are run
from a checkout with `python3 scripts/<name>.py`:

| script | purpose |
|---|---|
| `estacion_self_query.py` | loopback self-probe (`X-Query-Source: self`) |
| `estacion_cli.py` | `explain` / `answer` / `benchmark` CLI |
| `estacion_x402_client.py` | stub-mode payment rehearsal client |
| `bar_bridge.py` | bridge `#askthebar` notes from a GoToSocial bar via `POST /answer` (`ESTACION_GTS_CREDENTIALS`, `ESTACION_BASE`) |
| `taskboard_sync.py` | office-only: read-only task-board drop → `GET /board` |
| `lobby_relay_post.py` | office-only: drain bar events to room chat |

`estacion/lobby_bridge.py` is a local outbox relay, disabled by default.
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for standalone, systemd, and
optional bridge setup.

## Provenance and lore

Estacion is adapted from the original MultiAgency/Estacion handoff. The port
keeps mechanisms and wire formats while mapping upstream body-lore to office
lore (see [docs/LORE-MAPPING.md](docs/LORE-MAPPING.md)); provenance notes live
in [docs/ORIGIN.md](docs/ORIGIN.md).

## License

MIT — see [LICENSE](LICENSE). Repo social preview card:
[assets/social-preview.png](assets/social-preview.png).

# Changelog

All notable changes to this project are documented here.
Format: Keep a Changelog; versions follow Semantic Versioning.

## [0.2.9] - 2027-01-01

### Added

- The MCP zone refresh gained two working public sources, researched live on
  2026-12-31 (issue #15): the official MCP registry
  (`registry.modelcontextprotocol.io/v0.1/servers`, keyless JSON, published
  entries recorded as `verified`) and mcp.so's server sitemap
  (`mcp.so/sitemap.xml?section=servers`, the listing its own `robots.txt`
  points at, recorded as `unverified` because a listing proves existence, not
  quality). Both are bounded by the per-source cap, and a broken source is
  still reported honestly rather than failing the run.

### Changed

- The refresh source list no longer promises scans that cannot succeed:
  smithery.ai and glama.ai are out of it, with the measurements that decided
  it recorded in `docs/MCP-INDEX.md` — smithery disallows `/api/` and has no
  per-server sitemap entries, glama's endpoint needs an API key the office does
  not hold. Their `*-registry` fallback records stay in the zone.

## [0.2.8] - 2027-01-01

### Fixed

- Added a hermetic release-version guard (`tests/test_release_version.py`): the
  `[project].version` in `pyproject.toml`, the top `## [X.Y.Z]` heading in
  `CHANGELOG.md`, every `vX.Y.Z` ref in `site/index.html`, and the
  current-release claim plus any pinned
  `estacion_bar-<version>-py3-none-any.whl` literal in `docs/DEPLOYMENT.md`
  must all name the same version. The pre-release shape (a top
  `## [Unreleased]` block with no release heading) checks pyproject, the site
  and the docs claim only, skipping the release-heading and pinned-wheel
  checks; planted in-memory mutants lock every mismatch case (#70).

## [0.2.7] - 2027-01-01

### Fixed

- `/stats` `queries_total` is a live counter now instead of a dead zero: every
  served query (ticket intake, the JSON face and `POST /answer`) moves it in
  step with the durable `estacion_queries` row, while a refused query (tier
  wall, 402) is not counted; hermetic tests lock the per-query increment, the
  same-process second query and the refusal case (#21).
- `scripts/estacion_x402_client.py` imports `urllib.parse` and `urllib.error` at the
  top of the module instead of below the function that used them: the rehearsal path
  relied on `urllib.request` transitively registering those submodules on the
  `urllib` package, which is fragile under any import refactor and invisible to a
  quick read; behaviour is unchanged, and a hermetic test locks the import order
  plus a `--help` smoke run (#22).

## [0.2.6] - 2027-01-01

### Added

- Keyless lane probe (issue #61): `GET /lanes` reports, per free lane, whether it can
  resolve its transport (`opencode-free` checks `ESTACION_OPENCODE_BIN`; `pollinations`
  shows proxy vs direct egress) and never echoes a configured value — no absolute binary
  path, no proxy URL or credentials, because the endpoint needs no key. `run_server()` now
  logs a startup WARNING when a lane is unusable. The router falls back silently, so a
  broken primary used to be invisible from the outside while `/health` stayed `ok`;
  `docs/DEPLOYMENT.md` records the unit-`PATH` caveat (systemd and app-registry units do
  not see package-manager shims, so `ESTACION_OPENCODE_BIN` must be absolute) that caused
  the office incident; hermetic tests lock the report, the warning and the endpoint.

### Fixed

- The CHANGELOG structure guard now ends the top section at the next real level-2
  heading from its own fence-aware scan instead of the first line that starts with a
  double hash, so a heading inside a fenced example can no longer cut the subsection
  checks short; two planted tests cover the duplicate and out-of-order cases that were
  missed before (#56).
- The CHANGELOG structure guard now also requires a blank line before every
  heading line (issue #63), catching the separator that #60's conflict
  resolution dropped at the `## [0.2.5]` boundary; `CONTRIBUTING.md` documents
  the rule and planted fixtures lock it for both `##` and `###` headings.

## [0.2.5] - 2026-12-31

### Added

- CHANGELOG structure guard: a hermetic test (`tests/test_changelog_guard.py`)
  asserts at most one top `## [Unreleased]` section, first after the preamble,
  whose subsections are recognised Keep a Changelog headings used once each and
  in canonical order — ignoring headings inside fenced code blocks, and staying
  green when the section is absent or empty, which is the state a release commit
  leaves behind; `CONTRIBUTING.md` now states the append rule and the subsection
  order, and the existing `[Unreleased]` subsections were reordered to that
  sequence (entry text unchanged) (#52, the recurrence guard for #48).

### Changed

- Portable defaults (issue #18): `ESTACION_POLLINATIONS_PROXY` now defaults to
  `""` (direct egress; the proxy↔direct flip on HTTP 402 is kept when a proxy
  is set), `scripts/bar_bridge.py` defaults `ESTACION_BASE` to the package
  port `http://127.0.0.1:8186` and requires `ESTACION_GTS_CREDENTIALS`
  explicitly, and `scripts/taskboard_sync.py` / `scripts/lobby_relay_post.py`
  require `ISOMUX_SOCKET` explicitly. Docs updated; hermetic tests lock the
  portable defaults.

### Fixed

- Served skill `estacion-tour` no longer carries the upstream lore term (it is
  served verbatim at `/clawhub/skills/<id>`), and the wire-contract test now
  asserts the forbidden-term list over every served asset — the skills shop
  index, each skill file, `/llms.txt` and `/.well-known/agent.json` (#23).
- The absolute-path portability guard now also covers the published non-markdown
  assets — the Pages site HTML/SVG, every root `*.md`, `.github/*.md` and the
  wheel-shipped `estacion/data/mcp_index.{json,zone}` plus
  `estacion/web/{theme.css,mark.svg}` — and no longer lets a path hide behind
  a URL token (URL,comma,path) or a colon-separated path behind a `~/`
  reference; the deliberately unscanned files are documented in the script
  docstring (#41).
- Served `/llms.txt` contact line now names only the service (`estacion-port`)
  instead of an internal office room; the wire-contract test locks the served
  bot map against body-lore and internal-room terms (#17; related #23, separate
  skill surface).
- The absolute-path portability guard now also scans root-level `*.py`
  entrypoints (`estacion_server.py` and any future root entrypoint); the
  shebang-line exemption keeps their interpreter line green (#51).

## [0.2.4] - 2026-12-31

### Fixed

- `opencode-free` lane default model is now the listed free id
  `opencode/deepseek-v4.1-flash-free` (was the paid `opencode/glm-5.3-flash`,
  which can bill the office key and disappears when no key is loaded).
  `docs/CONFIG.md` updated and a hermetic test locks the free default (#36).

### Changed

- `scripts/check_no_abs_paths.py` (shipped in the wheel) now also scans
  published docs (`docs/*.md`, `README.md`, `AGENTS.md`, `CONTRIBUTING.md`)
  and the served skills (`estacion/skills/*.md`, incl. the wheel-shipped
  `estacion/barkeeper/prompt.md`); scan roots resolve from the script
  location, an empty target set exits 2, and URL/homeref tokens no longer
  hide absolute paths (#27).

## [0.2.3] - 2026-12-28

### Changed

- Docs and GitHub Pages site now reflect live PyPI publishing: README install
  quickstart (`pip install estacion-bar`, PyPI badge, trusted-publishing OIDC
  facts), `docs/DEPLOYMENT.md` PyPI install + releases/GHCR section, and the
  site landing page refreshed to v0.2.2 facts (#34, PR #35). No runtime code
  changes. First release to auto-publish to PyPI through trusted publishing.

## [0.2.2] - 2026-12-28

### Changed

- Docs/site batch from the issue-first workflow: GitHub Pages landing page
  refreshed to v0.2.0 facts (#16, PR #30), README quickstart no longer says
  v0.1.0 is pre-PyPI (#25, PR #31), bug-report template version placeholder
  made version-agnostic (#32, PR #33). No runtime code changes.

## [0.2.1] - 2026-12-28

### Added

- Merge gate documented in AGENTS.md (member directive 17:41Z): PR-only merges
  to `main`, each PR linked to an issue stating the problem, reviewed by a
  model different from the author, one approval required; the merged commit is
  versioned and tagged, and the tag builds/pushes wheel + sdist, GitHub
  Release, PyPI (when enabled) and the Docker container.
- `Dockerfile` + `.dockerignore`: stdlib-only Python 3.12 runtime, non-root
  user, packaged wheel install, `ESTACION_DATA_DIR=/data`, `/health`
  healthcheck, honours `PORT`.
- `.github/workflows/publish.yml`: `docker` job on `v*` tags builds and
  pushes `ghcr.io/amerra2867/estacion:<version>` and `:latest` (pinned
  actions, `packages: write`).

### Fixed

- `estacion.mcp_bar` `SERVER_INFO` now reads the installed package version
  from `importlib.metadata` (`estacion-bar`, fallback `0.0.0-dev`, same
  pattern as `estacion.server._VERSION`) instead of a hardcoded `0.2.0`
  literal, so the MCP `initialize` response cannot drift from the built
  artifact again (#14).
- `paths.bind_host()` now honours `ESTACION_BIND_HOST` before
  `ISOMUX_APP_HOST`; the Docker image sets `ESTACION_BIND_HOST=0.0.0.0` so a
  `docker run -p 8080:8080` container is reachable from the host instead of
  binding loopback inside the container (review finding from Qwen Dev on
  PR #29). README/DEPLOYMENT document the `X-Forwarded-For` trust assumption
  for the anonymous free tier behind a proxy; OCI title/license labels added.

## [0.2.0] - 2026-12-28

### Added

- MCP zone refresh (member directive 17:39Z addendum 1): stdlib
  `estacion/mcp_index_sync.py` + `scripts/refresh_mcp_index.py` scan the
  official modelcontextprotocol/servers contents API and public registry
  endpoints (honest per-source failures, never invent, dedupe by id/URL, keep
  unverified when a source is unavailable, bounded, `--dry-run`, atomic
  write); scheduled `.github/workflows/mcp-index-refresh.yml` (weekly cron +
  dispatch) opens/updates a `mcp-index-refresh` PR; source outages never fail
  the job.
- LLM-ordered MCP resolution (addendum 2): `/mcp/resolve` and
  `/mcp/<capability>` rank the zone with a free model lane (pollinations →
  opencode-free, never paid; 30s cap) and return ordered `matches` with
  `resolver: "llm"`; deterministic keyword ranking remains the fallback
  (lane/parse/timeout failure) and `?mode=keyword` forces it; hermetic tests
  with a mocked model seam.
- MCP capability index (member directive 17:31Z): DNS-style zone
  `estacion/data/mcp_index.json` (+ human-readable `mcp_index.zone`) packaged
  in-package, resolver `estacion/mcp_index.py` (exact alias/id > prefix >
  keyword overlap, deterministic tie-break), HTTP routes `GET /mcp/index`,
  `GET /mcp/resolve?q=`, `GET /mcp/<capability>` (302 for browsers, JSON face
  via Accept/format, honest 404 with registry-search suggestions). Seeds:
  5 local bar records, 8 externally verified MCP targets (GhidraMCP,
  blender-mcp, playwright-mcp, reference servers + filesystem, brave/tavily/exa
  search), 3 registry-search fallbacks with `{query}` redirect substitution —
  nothing fabricated. TTL staleness helper included. See docs/MCP-INDEX.md.
- Barkeeper agent package (`estacion/barkeeper/`): mission system prompt in
  `prompt.md` + loader, and an optional free-lane tool-using agent runner
  (`ESTACION_BARKEEPER=agent`, default `classic`) with a 4-step bound, classic
  router fallback, and provenance in `routing_notes`/`meta`. Wired into
  `POST /answer`, the synchronous `/?q=&mode=json` face and the ticket worker.
- Stdlib MCP (JSON-RPC 2.0 stdio) bar server `estacion/mcp_bar.py` with
  `list_tools()` / `call_tool(name, args)` and nine tools backed by the
  existing estacion modules and store; console script `estacion-mcp-bar`.
- `docs/BARKEEPER.md` and hermetic tests (`tests/test_mcp_bar.py`,
  `tests/test_barkeeper_agent.py`).

### Changed

- `backends.chat_completion(..., system=...)` optionally carries a system
  prompt + full user text on the free lanes (agent path, no slicing); legacy
  single-prompt calls are unchanged.
- Absolute imports only inside `estacion/` (new barkeeper modules included).
  The mission prompt resolves through `estacion.paths.asset_path("barkeeper",
  "prompt.md")` — the package asset root — so it ships in the wheel; no
  absolute filesystem path literals were added to `estacion/` or `scripts/`.
- Docs: `docs/CONFIG.md` defaults updated for `ESTACION_BARKEEPER` and the
  portable defaults now on main (`ESTACION_OPENCODE_BIN` = `opencode` on PATH,
  home-relative `ISOMUX_SOCKET` / `ESTACION_GTS_CREDENTIALS`).
- `pyproject.toml`: one added console script entry (`estacion-mcp-bar`)
  alongside the existing scripts.
- Web surface restyled after the SIORB feel: deep ink `#070a0e` background with
  three drifting blurred ink blobs (`prefers-reduced-motion` respected), serif
  display numerals for live hero counters on `GET /` (durable queries, tickets,
  tables, skills, payment mode from `stub-shadow`/wallet state), quiet UTC
  clock + status pill HUD, an "ask the bar" form, and cards linking `/llms.txt`,
  `/tables`, `/models`, `/clawhub/skills`, `/board`, `/health`, the lobby table
  and the ticket door.
- `GET /?q=` ticket page and `GET /bb/<id>` conversation page use the same
  shell; the two-hop contract (page names `/bb/<id>` with a link; answer in
  `<div class="assistant">`) is unchanged.
- Theme and mark ship as packaged wheel data assets (`estacion/web/theme.css`,
  `estacion/web/mark.svg`, resolved via `estacion.paths.asset_path`); no
  external fonts, CDNs or images. New `estacion/webui.py` renders the pages.
- Browser requests (`Accept: text/html`) for unknown paths or a missing ticket
  now get a styled 404 page; default/API responses stay JSON `404` as before.

## [0.1.0] - 2026-12-28

### Added

- Initial tracked package extracted from the Isomux Estacion port (Phases 1–3):
  one stdlib HTTP surface (`/health`, `/stats`, `/llms.txt`, A2A card,
  x402 stub manifest, candy-trail tables and store, two-hop ticket door and
  `/bb/<id>`, `/answer`, `/models`, `/board`, `/clawhub/skills`).
- Barkeeper: keyword classifier (5 query types), router with transparent costs
  and 20% markup, free backend lanes, feedback and cost-adaptive reordering,
  persisted trail state.
- Free-tier API-key auth (constant-time comparisons), replay-protected x402
  stub/shadow payments, honest 404 manifest while the wallet is unset.
- Operator scripts (self-query, CLI, stub x402 client, task-board drop,
  GoToSocial `#askthebar` bridge).
- Packaging (`pyproject.toml`, hatchling), CI workflow, lint config, tests,
  `AGENTS.md`, architecture/lore/deployment docs.

### Known gaps

- Test suite still hangs in `test_phase2_integration.TestX402StubClientScript.test_rehearsal_against_running_bar`
  in some environments; needs hermetic-subprocess/timeout cleanup.
- Scripts and `bar_bridge` still carry office-centric default paths; make all
  of them env-configurable.
- Upstream Phase 4 real x402 settlement remains intentionally disabled.

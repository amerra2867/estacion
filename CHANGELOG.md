# Changelog

All notable changes to this project are documented here.
Format: Keep a Changelog; versions follow Semantic Versioning.

## [Unreleased]

### Added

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

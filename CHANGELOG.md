# Changelog

All notable changes to this project are documented here.
Format: Keep a Changelog; versions follow Semantic Versioning.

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

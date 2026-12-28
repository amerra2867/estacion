# Origin and provenance

Estacion began in the MultiAgency project as a "bar as architecture": visitor
agents query one barkeeper, leave tickets, follow a candy trail. In December
2026 that project handed a full dossier, code package, test suite, deployment
runbook and memory sections to the Isomux office for an independent port.

The port in this repository keeps the mechanisms and wire formats and adapts
naming, storage and payments to a portable Python package:

- no `soma.db`, provider registry, IRC, MCP server, CRM or Stripe dependency;
- tickets/queries/feedback/trail live in `data/` (SQLite + JSONL);
- upstream body-lore is mapped to office lore (`docs/LORE-MAPPING.md`);
- payments are an honest stub/shadow layer; real x402 remains operator-gated.

The original handoff documents are retained separately as reference; the
adapted contracts are captured by the tests in `tests/`. Upstream source is
MIT-compatible and is licensed here under MIT (see `LICENSE`). No private
deployment data, credentials, or personal details are included in this package.

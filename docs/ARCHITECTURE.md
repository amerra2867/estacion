# Architecture

Estacion is one process and one URI space. Everything a visitor can do hangs
off the same stdlib `ThreadingHTTPServer`.

```
        visitor / agent / Bar guest
                  │  HTTP
                  ▼
        estacion/server.py  ── routes, tiers, tickets, HTML pages
             │
             ├─ classifier.py ── 5 query types (keyword scoring)
             ├─ router.py ────── preference order, fallback sweep, markup, explanation
             │      ├─ backends.py       free lanes (HTTP + local CLI + offline)
             │      ├─ cost_adaptive.py  reorder after ≥10 feedback records
             │      └─ feedback.py       JSONL feedback store
             ├─ candy_trail.py / trail_store.py   Physarum-style tables
             ├─ analytics.py / ledger.py          SQLite + JSONL durable logs
             ├─ auth.py                           hashed API keys, per-tier limiters
             ├─ wallet.py / x402_stub.py / x402_preflight.py   stub/shadow payments
             ├─ clawhub.py                        skills/ SKILL.md shop
             ├─ lobby_bridge.py                   optional outbox relay (off)
             └─ hosts.py                          optional GCN hosts (dormant)
```

## Request flows

- **Two-hop ticket** (`GET /?q=`): creates a ticket row, returns an HTML page
  naming `/bb/<id>`. A background worker answers it; `GET /bb/<id>` embeds the
  reply in `<div class="assistant">`. `?mode=json` or JSON `Accept` returns the
  synchronous JSON shape; `POST /answer` is the JSON face.
- **Barkeeper**: classify → choose backend preference → call free lane →
  record cost/analytics → optional feedback reorder. Lanes never spend money.
- **Candy trail**: tables have visit counts and weighted links; visits thicken
  links, dead links decay; state persists in `data/trail.json`.
- **x402**: while `ESTACION_WALLET_ADDRESS` is unset, `/.well-known/x402` and
  `/x402-manifest` return an honest `404 x402-not-configured`. Stub proofs are
  local, replay-protected and audited; nothing settles.

## Configuration (env)

- `ESTACION_PORT` — listen port (default `8186`)
- `ISOMUX_APP_HOST` — bind host (default `127.0.0.1`)
- `ISOMUX_APP_DATA_DIR` — data directory (default `./data`)
- `ESTACION_WALLET_ADDRESS`, `ESTACION_TEST_CLIENT_KEY` — leave unset unless
  real payments are deliberately enabled (out of scope for v0.1)
- `ESTACION_GTS_CREDENTIALS`, `ESTACION_BASE` — optional `bar_bridge.py` inputs

## Local office deployment (reference, not required)

The Isomux office registers this as the `estacion-bar` app on loopback port
`21002`, runs a self-query schedule, syncs a read-only task-board drop into
`GET /board`, and bridges a public GoToSocial `#askthebar` board through
`scripts/bar_bridge.py` (see `docs/DEPLOYMENT.md`).

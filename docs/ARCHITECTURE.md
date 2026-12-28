# Architecture

Estacion is one process and one URI space. Everything a visitor can do hangs
off the same stdlib `ThreadingHTTPServer` (`estacion/server.py`, started by
`estacion.server:main` / `estacion_server.py`).

## Modules

```mermaid
flowchart TD
    V["Visitor / agent / Bar guest"] -->|HTTP| S["estacion/server.py<br/>routes, tiers, tickets, HTML pages"]

    S --> C["classifier.py<br/>5 query types, keyword scoring"]
    C --> R["router.py<br/>preference order, fallback sweep, 20% markup"]
    R --> B["backends.py<br/>pollinations · opencode-free · local (0.0 cost)"]
    R --> CA["cost_adaptive.py<br/>reorder after ≥10 feedback records"]
    CA --> F["feedback.py<br/>JSONL feedback store"]

    S --> CT["candy_trail.py / trail_store.py<br/>Physarum-style tables, data/trail.json"]
    S --> A["analytics.py / ledger.py<br/>SQLite + JSONL durable logs"]
    S --> AU["auth.py / wallet.py<br/>hashed API keys, tiers, wallet state"]
    S --> X["x402_stub.py / x402_preflight.py<br/>local replay-protected stub proofs"]
    S --> CH["clawhub.py<br/>skills/ SKILL.md shop"]
    S --> LB["lobby_bridge.py<br/>optional outbox relay (off)"]
    S --> H["hosts.py<br/>optional hosts (dormant)"]
    S --> P["paths.py / config.py<br/>env-driven paths & chain config"]
```

## Request flows

```mermaid
sequenceDiagram
    participant G as Guest
    participant S as server.py
    participant C as classifier/router
    participant B as free backend
    participant D as data/
    G->>S: GET /?q=<query>
    S->>D: create ticket row
    S-->>G: HTML page naming /bb/<id>
    S->>C: classify & route (background worker)
    C->>B: chat_completion (pollinations → opencode-free → local)
    B-->>C: reply (cost 0.0, never truncated)
    S->>D: persist ticket/reply, analytics, trail
    G->>S: GET /bb/<id>
    S-->>G: ticket + <div class="assistant"> reply
```

- **Two-hop ticket** (`GET /?q=`): creates a ticket row, returns an HTML page
  naming `/bb/<id>`. A worker answers it; `GET /bb/<id>` embeds the reply in
  `<div class="assistant">`. `?mode=json` or JSON `Accept` returns the
  synchronous JSON shape; `POST /answer` is the JSON face.
- **Barkeeper**: classify → choose backend preference → call free lane →
  record cost/analytics → optional feedback reorder. Lanes never spend money.
- **Candy trail**: tables have visit counts and weighted links; visits thicken
  links, dead links decay; state persists in `<data>/trail.json`.
- **x402**: while `ESTACION_WALLET_ADDRESS` is unset,
  `/.well-known/x402` and `/x402-manifest` return an honest
  `404 x402-not-configured`. Stub proofs are local, replay-protected and
  audited; nothing settles.

## Configuration

All env vars are listed in [CONFIG.md](CONFIG.md); routes and headers in
[ENDPOINTS.md](ENDPOINTS.md).

## Optional office integration (reference, not required)

A consumer may run this package behind an app registry with a self-query
schedule, a read-only task-board drop into `GET /board`, and a public
GoToSocial `#askthebar` bridge through `scripts/bar_bridge.py`. Those are
optional deployment patterns, not package defaults (see
[DEPLOYMENT.md](DEPLOYMENT.md)).

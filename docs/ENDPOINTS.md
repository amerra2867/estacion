# HTTP surface

All routes live on one `ThreadingHTTPServer` (`estacion/server.py`). Unknown
paths return `404 {"error": "Not found"}`. Request bodies and `q` queries are
bounded: `MAX_QUERY_LENGTH = 8192` characters, `POST` body limit
`MAX_QUERY_LENGTH + 1024` bytes; oversized input returns `400` with an explicit
error, never silent truncation.

## Headers

| header | used by | meaning |
|---|---|---|
| `X-API-Key` | `GET /?q=`, `POST /answer` | hashed key looked up in `<data>/api_keys.json`; raises daily tier (`free` 3, `tools` 10000, `pro` 100000); constant-time compare |
| `X-Visitor-ID` | `GET /table/<name>` | visitor identity for candy-trail link weights |
| `X-Query-Source` | `GET /?q=`, `POST /answer` | `self` from loopback marks an internal probe (exempt from the anonymous tier, logged as `self`) |
| `X-Payment-Proof` | `GET /?q=`, `POST /answer` | x402 **stub** proof; verified locally, replay-protected and audited, never settled |
| `X-Admin-Key` | admin surface | operator key (never commit or print) |
| `X-Forwarded-For` | client IP resolution | used to derive the anonymous tier key |

## GET routes

| route | status | response |
|---|---|---|
| `/` | 200 | mobile-friendly HTML landing page |
| `/health` | 200 | `{"status":"ok","service":"estacion","version":"0.2.0-port","surface":"estacion-port"}` |
| `/stats` | 200 | process counters (`queries_total`, `queries_paid`, `queries_free`, `revenue_usd`, `errors`, `uptime_seconds`, `price_per_query`, `free_tier_daily_limit`, `free_tier_users_today`), `durable`, `payment_mode: "stub-shadow"`, `wallet_set` |
| `/llms.txt` | 200 | plain-text bot map listing the endpoints and free tier |
| `/.well-known/agent.json` | 200 | A2A card with `skills` (`answer`, `ticket`, `tables`, `skills-shop`), `capabilities.streaming: false`, `authentication.schemes: ["x402-stub","api-key"]` |
| `/.well-known/x402`, `/x402-manifest` | 404 while `ESTACION_WALLET_ADDRESS` unset; else 200 | `{"error":"x402-not-configured", ...}` or `{"x402": ..., "network": ..., "mode":"stub"}` |
| `/clawhub/skills` | 200 | `{"skills": [...]}` from `skills/` (or `ESTACION_SKILLS_DIR`) |
| `/clawhub/skills/<id>` | 200 / 400 / 404 | `text/markdown` SKILL.md body, or JSON error |
| `/tables` | 200 | candy-trail summary (`trail.summary()`) |
| `/table/<name>?q=<context>` | 200 / 400 / 404 | visit page from `candy_trail`; `/table` defaults to `lobby`; unknown table lists `available` |
| `/models` | 200 | `{"backends": router.list_backends()}` (free lanes + transparent costs) |
| `/board` | 200 | read-only `data/board.json` drop, or `{"status":"no-drop-yet", ...}` until `scripts/taskboard_sync.py` runs |
| `/?q=<query>` | 200 / 400 / 402 | **two-hop ticket door** (default): HTML ticket page naming `/bb/<id>`, answered by a background worker. `?mode=json` (or JSON `Accept`) returns synchronous JSON; `?format=ticket` forces the page. Missing `q` → 400; anonymous tier exhausted → 402 with x402-stub requirements |
| `/bb/<id>` | 200 / 404 | ticket HTML page with status and `<div class="assistant">` reply; unknown id → 404 |

## POST routes

| route | status | response |
|---|---|---|
| `/answer` | 200 / 400 / 402 | `{"query": ...}` synchronous JSON face; same auth/tier/stub-payment rules as `GET /?q=`. Missing `query` → 400 |
| `/webhook` | 501 | `{"error":"webhook-not-configured", ...}` — no billing provider in the port |

## Free tier and payments

Anonymous visitors get 3 queries/day per client IP; `X-API-Key` raises the
limit per tier; `X-Query-Source: self` from loopback is an internal probe.
`X-Payment-Proof` is verified locally in shadow mode (proofs are audited and
replay-protected, never settled). While `ESTACION_WALLET_ADDRESS` is unset, the
manifest routes return the honest `404 x402-not-configured`.

# Configuration (environment variables)

Every variable read by this package is listed below. Nothing is required for a
standalone local run; defaults bind loopback and keep all state in `<repo>/data`.

## Server and paths

| variable | default | read by | purpose |
|---|---|---|---|
| `PORT` | — | `estacion/paths.py` | app-registry port override; wins over `ESTACION_PORT` |
| `ESTACION_PORT` | `8186` | `estacion/paths.py`, `estacion/server.py` | listen port (also `estacion --port`) |
| `ISOMUX_APP_HOST` | `127.0.0.1` | `estacion/paths.py` | bind host |
| `ISOMUX_APP_DATA_DIR` | — | `estacion/paths.py` | app-registry data dir; wins over `ESTACION_DATA_DIR` |
| `ESTACION_DATA_DIR` | `<repo>/data` | `paths.py`, `scripts/*` | persistent state: SQLite tickets/ledger, JSONL cost/feedback, `trail.json`, `api_keys.json`, `board.json`, bar-bridge state |
| `ESTACION_SKILLS_DIR` | package-local `skills/` | `estacion/clawhub.py` | override skil shop directory |

## Free backends

| variable | default | read by | purpose |
|---|---|---|---|
| `ESTACION_BACKEND_TIMEOUT` | `25` | `estacion/backends.py` | HTTP timeout (seconds) for the Pollinations lane |
| `ESTACION_OPENCODE_TIMEOUT` | `120` | `estacion/backends.py` | subprocess timeout (seconds) for `opencode run` |
| `ESTACION_OPENCODE_FAMILY` | `opencode/glm-5.3-flash` | `estacion/backends.py` | free model family passed to `opencode run -m` |
| `ESTACION_OPENCODE_BIN` | office-specific absolute path | `estacion/backends.py` | path to the `opencode` CLI; **set this on portable installs** |
| `ESTACION_POLLINATIONS_PROXY` | `http://127.0.0.1:8899` | `estacion/backends.py` | HTTP proxy for Pollinations free lane; set to `""` for direct egress. The lane switches to the other egress once on HTTP 402 free-limit |

## Payments (disabled by default)

| variable | default | read by | purpose |
|---|---|---|---|
| `ESTACION_WALLET_ADDRESS` | unset | `estacion/wallet.py`, `estacion/server.py` | honest `404 x402-not-configured` while unset. Do not set unless real x402 settlement is deliberately approved |
| `ESTACION_WALLET_PRIVATE_KEY` | unset | `estacion/wallet.py` | wallet signing key; never commit or print |
| `ESTACION_NETWORK` | from `ESTACION_CHAIN` | `estacion/wallet.py` | CAIP-2 network override (`eip155:8453` / `eip155:84532`) |
| `ESTACION_CHAIN` | `sepolia` | `estacion/config.py` | `sepolia` or `mainnet`; cached once per process |
| `BASE_SEPOLIA_RPC` | `https://sepolia.base.org` | `estacion/config.py` | Sepolia RPC override |
| `BASE_MAINNET_RPC` | `https://mainnet.base.org` | `estacion/config.py` | Mainnet RPC override |

## Optional office / bridge scripts

These are not needed to run the package; their defaults are office-specific.

| variable | default | read by | purpose |
|---|---|---|---|
| `ESTACION_BASE` | `http://127.0.0.1:21002` | `scripts/bar_bridge.py` | base URL of the bar to call (`POST /answer`) |
| `ESTACION_GTS_CREDENTIALS` | office-local JSON path | `scripts/bar_bridge.py` | JSON file holding `instance` and `access_token` for the GoToSocial bar bridge; supply your own path, never commit it |
| `ISOMUX_SOCKET` | office-local socket path | `scripts/taskboard_sync.py`, `scripts/lobby_relay_post.py` | office authority socket (office-only integrations) |
| `ISOMUX_TURN` | — | `scripts/taskboard_sync.py`, `scripts/lobby_relay_post.py` | active turn handle for office API calls |
| `ESTACION_LOBBY_ROOM` | — | `scripts/lobby_relay_post.py` | default `--room` for the lobby relay |
| `ESTACION_TEST_PORT` | `18186` / `18187` / `18188` | `tests/*` | override the fixed test listen ports when sessions overlap |

## Request headers

See [ENDPOINTS.md](ENDPOINTS.md) for `X-API-Key`, `X-Visitor-ID`,
`X-Query-Source`, `X-Payment-Proof`, `X-Admin-Key`, and `X-Forwarded-For`.

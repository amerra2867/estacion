# Configuration (environment variables)

Every variable read by this package is listed below. Nothing is required for a
standalone local run; defaults bind loopback. Note that the default data dir is
`<parent of installed estacion package>/data` (`estacion/paths.py`): that is
`<repo>/data` in a source checkout, but `site-packages/data` in an installed
wheel. Set `ESTACION_DATA_DIR` to a writable path for installed wheels.

## Server and paths

| variable | default | read by | purpose |
|---|---|---|---|
| `PORT` | — | `estacion/paths.py` | app-registry port override; wins over `ESTACION_PORT` |
| `ESTACION_PORT` | `8186` | `estacion/paths.py`, `estacion/server.py` | listen port (also `estacion --port`) |
| `ISOMUX_APP_HOST` | `127.0.0.1` | `estacion/paths.py` | bind host |
| `ISOMUX_APP_DATA_DIR` | — | `estacion/paths.py` | app-registry data dir; wins over `ESTACION_DATA_DIR` |
| `ESTACION_DATA_DIR` | `<parent of installed estacion package>/data` | `paths.py`, `scripts/*` | persistent state: SQLite tickets/ledger, JSONL cost/feedback, `trail.json`, `api_keys.json`, `board.json`, bar-bridge state. `<repo>/data` in a checkout; `site-packages/data` in an installed wheel — set explicitly for wheels |
| `ESTACION_SKILLS_DIR` | package-local `skills/` | `estacion/clawhub.py` | override skil shop directory |

## Free backends

| variable | default | read by | purpose |
|---|---|---|---|
| `ESTACION_BACKEND_TIMEOUT` | `25` | `estacion/backends.py` | HTTP timeout (seconds) for the Pollinations lane |
| `ESTACION_OPENCODE_TIMEOUT` | `120` | `estacion/backends.py` | subprocess timeout (seconds) for `opencode run` |
| `ESTACION_OPENCODE_FAMILY` | `opencode/deepseek-v4.1-flash-free` | `estacion/backends.py` | free model id passed to `opencode run -m` (must be a listed `isFree: true` opencode model; a paid id spends on the office key and is hidden without one) |
| `ESTACION_OPENCODE_BIN` | `opencode` (resolved on `PATH`) | `estacion/backends.py` | path to the `opencode` CLI for the opencode-free lane; set it when the PATH shim differs (e.g. the office harness's bundled binary) |
| `ESTACION_POLLINATIONS_PROXY` | office-local `http://127.0.0.1:8899` | `estacion/backends.py` | HTTP proxy for Pollinations free lane; the default is office-local and must be overridden or set to `""` for direct egress on portable installs. The lane switches to the other egress once on HTTP 402 free-limit |

## Barkeeper agent

| variable | default | read by | purpose |
|---|---|---|---|
| `ESTACION_BARKEEPER` | `classic` | `estacion/barkeeper/agent.py`, `estacion/server.py` | `classic` = classifier + router (default, unchanged); `agent` = free-lane tool-using barkeeper (pollinations → opencode-free, max 4 steps) with classic fallback |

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
| `ESTACION_BASE` | office-local loopback URL | `scripts/bar_bridge.py` | base URL of the bar to call (`POST /answer`); set this explicitly (e.g. `http://127.0.0.1:8186` for a standalone bar) |
| `ESTACION_GTS_CREDENTIALS` | `~/identities/gotosocial.json` | `scripts/bar_bridge.py` | JSON file holding `instance` and `access_token` for the GoToSocial bar bridge; supply your own path, never commit it |
| `ISOMUX_SOCKET` | `~/.isomux/opencode/authority/authority.sock` | `scripts/taskboard_sync.py`, `scripts/lobby_relay_post.py` | office authority socket (office-only integrations) |
| `ISOMUX_TURN` | — | `scripts/taskboard_sync.py`, `scripts/lobby_relay_post.py` | active turn handle for office API calls |
| `ESTACION_LOBBY_ROOM` | — | `scripts/lobby_relay_post.py` | default `--room` for the lobby relay |
| `ESTACION_TEST_PORT` | `18186` / `18187` / `18188` | `tests/*` | override the fixed test listen ports when sessions overlap |

## Request headers

See [ENDPOINTS.md](ENDPOINTS.md) for `X-API-Key`, `X-Visitor-ID`,
`X-Query-Source`, `X-Payment-Proof`, `X-Admin-Key`, and `X-Forwarded-For`.

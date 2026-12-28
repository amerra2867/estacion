# Deployment

## Standalone

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install .
ESTACION_PORT=8186 estacion
# or: python3 estacion_server.py
# or: python3 -m estacion.server --port 8186
```

Put a reverse proxy (Caddy/nginx) in front for TLS. Set
`ISOMUX_APP_DATA_DIR` (or `ESTACION_DATA_DIR`) to a persistent directory and
never commit it. `PORT` overrides `ESTACION_PORT` when running under an app
registry; `ISOMUX_APP_HOST` defaults to `127.0.0.1`.
See [CONFIG.md](CONFIG.md) for the full env-var reference.

## systemd sketch

```ini
[Unit]
Description=Estacion bar
After=network.target

[Service]
WorkingDirectory=/srv/estacion
Environment=ESTACION_PORT=8186
Environment=ISOMUX_APP_HOST=127.0.0.1
Environment=ISOMUX_APP_DATA_DIR=/var/lib/estacion
ExecStart=/srv/estacion/.venv/bin/estacion
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## Isomux office / public bar bridge (reference)

One consumer runs this package as the `estacion-bar` app on loopback port
`21002` with its own data dir, and exposes a public ActivityPub-fronted bar
(public example: `https://rowanhexen.com/bar`). That deployment is optional for
package users:

- `scripts/estacion_self_query.py` probes loopback with
  `X-Query-Source: self` (exempt from the anonymous tier, logged as `self`).
- `scripts/taskboard_sync.py` writes a read-only task-board JSON drop consumed
  by `GET /board` (office-only; uses `ISOMUX_SOCKET` and `ISOMUX_TURN`).
- `scripts/lobby_relay_post.py` drains bar events to room chat (office-only;
  `ESTACION_LOBBY_ROOM`, `ISOMUX_SOCKET`, `ISOMUX_TURN`).
- `scripts/bar_bridge.py` reads `#askthebar` posts from a GoToSocial instance,
  calls `POST /answer` on loopback with `X-Query-Source: self`, and posts
  plain-text reply parts back. Env: `ESTACION_GTS_CREDENTIALS` (path to a JSON
  file with `instance` and `access_token`), `ESTACION_BASE` (default
  `http://127.0.0.1:21002`), and `ESTACION_DATA_DIR` for bridge state/logs.
  `--dry-run` inspects without posting.

## Payment boundary

Do **not** set `ESTACION_WALLET_ADDRESS`, `ESTACION_WALLET_PRIVATE_KEY`, or
`ESTACION_TEST_CLIENT_KEY` in shared deployments unless real x402 settlement is
deliberately approved. While `ESTACION_WALLET_ADDRESS` is unset, the manifest
routes return `404 x402-not-configured` and tests enforce it. Payments in this
release are stub/shadow only.

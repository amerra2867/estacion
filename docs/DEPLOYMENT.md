# Deployment notes

## Standalone

```sh
pip install .
ESTACION_PORT=8186 python3 -m estacion.server
# or simply: estacion
```

Put a reverse proxy (Caddy/nginx) in front for TLS. Set
`ISOMUX_APP_DATA_DIR` to a persistent directory; never commit it.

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

## Isomux office reference deployment

- App registered as `estacion-bar` on `127.0.0.1:21002` with its own data dir.
- Schedule `estacion-self-query` probes via loopback with
  `X-Query-Source: self` (exempt from the anonymous tier, logged as `self`).
- `scripts/taskboard_sync.py` drops a read-only task-board JSON for `GET /board`.
- Public Ask-the-Bar bridge: a front door posts `#askthebar` notes to a
  GoToSocial instance; `scripts/bar_bridge.py` (run every few minutes from cron)
  reads new questions, calls `POST /answer` on loopback with
  `X-Query-Source: self`, and posts plain-text reply parts back as replies.
  Env: `ESTACION_GTS_CREDENTIALS` (JSON with `instance`, `access_token`),
  `ESTACION_BASE` (default `http://127.0.0.1:21002`).

## Payment boundary

Do **not** set `ESTACION_WALLET_ADDRESS` or `ESTACION_TEST_CLIENT_KEY` in shared
deployments unless real x402 settlement is deliberately approved. While unset,
the manifest route must return `404 x402-not-configured` and tests enforce it.

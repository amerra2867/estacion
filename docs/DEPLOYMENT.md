# Deployment

## Standalone

Install from PyPI (published as `estacion-bar`, current release 0.2.4):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install estacion-bar
export ESTACION_DATA_DIR=/var/lib/estacion        # writable, persistent, never commit
estacion --port 8186
```

Or install from a source checkout:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
export ESTACION_DATA_DIR=/var/lib/estacion        # writable, persistent, never commit
estacion --port 8186
# or: python3 estacion_server.py
# or: python3 -m estacion.server --port 8186
```

Put a reverse proxy (Caddy/nginx) in front for TLS. `PORT` overrides
`ESTACION_PORT` when running under an app registry; `ISOMUX_APP_HOST` defaults
to `127.0.0.1`. See [CONFIG.md](CONFIG.md) for the full env-var reference.

**Portable-backend note:** `ESTACION_POLLINATIONS_PROXY` defaults to an
office-local loopback proxy (`127.0.0.1:8899`): on any machine that is not
that office set it to `""` for direct egress (or your own proxy).
`ESTACION_OPENCODE_BIN` defaults to `opencode` on `PATH`; set it to the full
path when your PATH shim differs (the office harness does). The optional
office scripts resolve their credential/socket defaults under the current
user's home (`~/identities/gotosocial.json`,
`~/.isomux/opencode/authority/authority.sock`); set `ESTACION_GTS_CREDENTIALS`
or `ISOMUX_SOCKET` for any other layout.

## systemd sketch

```ini
[Unit]
Description=Estacion bar
After=network.target

[Service]
WorkingDirectory=/srv/estacion
Environment=ESTACION_PORT=8186
Environment=ISOMUX_APP_HOST=127.0.0.1
Environment=ESTACION_DATA_DIR=/var/lib/estacion
ExecStart=/srv/estacion/.venv/bin/estacion
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## Docker

```sh
docker run --rm -p 8080:8080 -v estacion-data:/data ghcr.io/amerra2867/estacion:latest
curl -fsS http://127.0.0.1:8080/health
```

The image sets `ESTACION_BIND_HOST=0.0.0.0` (the container's loopback is not
reachable from the host), `PORT=8080`, `ESTACION_DATA_DIR=/data`, and runs as
non-root uid 10001. Put a reverse proxy (Caddy/nginx) in front for TLS and
make it overwrite `X-Forwarded-For`: the anonymous free tier keys on the
rightmost `X-Forwarded-For` value, which is client-settable on a direct
connection (documented V1 residual).

## Releases and PyPI publishing

Every `v*` tag runs `.github/workflows/publish.yml`, which:

- builds the wheel + sdist and creates the GitHub Release;
- uploads both artifacts to PyPI project `estacion-bar` via trusted publishing
  (OIDC with `id-token: write` and `environment: pypi`, action
  `pypa/gh-action-pypi-publish`; no API token secret is stored), gated on the
  repository variable `PYPI_TRUSTED_PUBLISHER=true` and the trusted publisher
  configured on pypi.org for owner `amerra2867`, repo `estacion`, workflow
  `publish.yml`, environment `pypi`;
- builds and pushes the Docker image to `ghcr.io/amerra2867/estacion:<version>`
  and `:latest` (independent of PyPI).

`estacion-bar` 0.2.2 is the first PyPI release; install it with
`pip install estacion-bar`.

## Optional office / bar bridge pattern (reference example)

One consumer runs this package behind a reverse proxy and bridges it to a
public ActivityPub-fronted bar (public example: `https://rowanhexen.com/bar`).
That deployment is optional and its office-specific names, ports and schedules
are intentionally not fixed defaults here:

- `scripts/estacion_self_query.py` probes loopback with
  `X-Query-Source: self` (exempt from the anonymous tier, logged as `self`).
- `scripts/taskboard_sync.py` and `scripts/lobby_relay_post.py` are
  office-only integrations that talk to a local authority socket
  (`ISOMUX_SOCKET`, `ISOMUX_TURN`); `taskboard_sync.py` writes the read-only
  drop consumed by `GET /board`.
- `scripts/bar_bridge.py` reads `#askthebar` posts from a GoToSocial instance,
  calls `POST /answer` on the configured bar URL with
  `X-Query-Source: self`, and posts plain-text reply parts back. Set
  `ESTACION_BASE` to your bar URL (the script's built-in fallback is
  office-specific; standalone bars normally use `http://127.0.0.1:8186`),
  `ESTACION_GTS_CREDENTIALS` to a JSON file holding `instance` and
  `access_token`, and `ESTACION_DATA_DIR` for bridge state/logs.
  `--dry-run` inspects without posting.

## Payment boundary

Do **not** set `ESTACION_WALLET_ADDRESS`, `ESTACION_WALLET_PRIVATE_KEY`, or
`ESTACION_TEST_CLIENT_KEY` in shared deployments unless real x402 settlement is
deliberately approved. While `ESTACION_WALLET_ADDRESS` is unset, the manifest
routes return `404 x402-not-configured` and tests enforce it. Payments in this
release are stub/shadow only.

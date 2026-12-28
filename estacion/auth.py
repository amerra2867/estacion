"""Estacion API key authentication — ported (isomux).

Upstream bridged to the gateway's Stripe subscription DB. The port reads
hashed keys from port/data/api_keys.json (list of {key_hash, tier, created_at,
active}). Carried-over audit fix (backups-PS fact 4): key comparison uses
hmac.compare_digest, never `!=`/`==` on secret material.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# Tier defaults (upstream: free 3/day, tools 10000/day $9/mo, pro 100000/day $49/mo)
TIERS: dict[str, int] = {"free": 3, "tools": 10000, "pro": 100000}
from .paths import data_dir

_API_KEYS_FILE = data_dir() / "api_keys.json"


def hash_key(key: str) -> str:
    """SHA-256 hash of an API key."""
    return hashlib.sha256(key.encode(encoding="utf-8")).hexdigest()


@dataclass
class ApiKeyInfo:
    key_hash: str
    tier: str
    created_at: str
    active: bool = True


@dataclass
class AuthResult:
    authenticated: bool
    tier: str = "free"
    daily_limit: int = 3
    api_key_info: ApiKeyInfo | None = None


def _lookup_key(key_hash: str) -> ApiKeyInfo | None:
    """Look up a hashed API key in the port's keys file (constant-time compare)."""
    if not _API_KEYS_FILE.exists():
        return None
    try:
        entries = json.loads(_API_KEYS_FILE.read_text())
    except Exception as exc:
        logger.warning("api keys file unreadable: %s", exc)
        return None
    for entry in entries:
        stored = str(entry.get("key_hash", ""))
        # Audit fix: constant-time comparison, never `!=` on key material.
        if hmac.compare_digest(stored, key_hash):
            return ApiKeyInfo(
                key_hash=stored,
                tier=str(entry.get("tier", "free")),
                created_at=str(entry.get("created_at", "")),
                active=bool(entry.get("active", True)),
            )
    return None


def authenticate(headers: dict[str, str]) -> AuthResult:
    """Authenticate a request from headers (X-API-Key or Bearer)."""
    key: str | None = None
    if "X-API-Key" in headers:
        key = headers["X-API-Key"].strip()
    elif "x-api-key" in headers:
        key = headers["x-api-key"].strip()
    if not key and "Authorization" in headers:
        auth = headers["Authorization"].strip()
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    if not key:
        return AuthResult(authenticated=False, tier="free", daily_limit=TIERS["free"])
    info = _lookup_key(hash_key(key))
    if info is None or not info.active:
        return AuthResult(authenticated=False, tier="free", daily_limit=TIERS["free"], api_key_info=info)
    tier_limit = TIERS.get(info.tier, TIERS["free"])
    return AuthResult(authenticated=True, tier=info.tier, daily_limit=tier_limit, api_key_info=info)


class TierRateLimiter:
    """Per-tier rate limiter with in-memory counters (upstream, ported as-is)."""

    def __init__(self) -> None:
        self._counters: dict[str, tuple[int, float]] = {}

    def check(self, key: str, daily_limit: int) -> bool:
        """Check if a request is within the daily limit (24h window)."""
        now = time.time()
        entry = self._counters.get(key)
        if entry is None:
            self._counters[key] = (1, now)
            return True
        count, first_seen = entry
        if now - first_seen > 86400:
            self._counters[key] = (1, now)
            return True
        if count < daily_limit:
            self._counters[key] = (count + 1, first_seen)
            return True
        return False

    def remaining(self, key: str, daily_limit: int) -> int:
        """Return remaining requests for today."""
        entry = self._counters.get(key)
        if entry is None:
            return daily_limit
        count, first_seen = entry
        now = time.time()
        if now - first_seen > 86400:
            return daily_limit
        return max(0, daily_limit - count)

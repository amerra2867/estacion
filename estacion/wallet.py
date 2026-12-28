"""Estacion wallet — ported (isomux).

Upstream stored wallets in the body's soma.db. The port stores at most one
wallet file at port/data/wallet.json, created ONLY by wallet_from_env() (the
member's env vars) or an explicit create call. In the v1 port the wallet stays
UNSET (funded-credential boundary, member-only): every consumer must treat
None as "x402 not configured" and answer with an honest 404, never a fake
requirement (R473540 honesty fact).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .config import active_chain
from .shared_types import JsonDict

from .paths import data_dir

_DATA_DIR = data_dir()
_WALLET_FILE = _DATA_DIR / "wallet.json"

_EMPTY: str = ""


@dataclass
class EstacionWallet:
    """A loaded Estacion wallet (upstream shape kept)."""

    address: str
    network: str  # eip155:84532 (sepolia) or eip155:8453 (mainnet)
    private_key: str  # hex, 0x-prefixed

    @property
    def pay_to(self) -> str:
        """Alias for x402 ResourceConfig."""
        return self.address

    def to_dict(self) -> JsonDict:
        """Serialize wallet credentials to a JSON-safe payload."""
        return {
            "address": self.address,
            "network": self.network,
            "private_key": self.private_key,
        }

    @classmethod
    def from_dict(cls, data: JsonDict) -> EstacionWallet | None:
        """Restore a wallet from a JSON-safe payload."""
        try:
            address = str(data.get("address") or _EMPTY)
            network = str(data.get("network") or _EMPTY)
            private_key = str(data.get("private_key") or _EMPTY)
            if not address or not network or not private_key:
                return None
            return EstacionWallet(address=address, network=network, private_key=private_key)
        except Exception:
            return None


def load_wallet(chain_id: int | None = None) -> EstacionWallet | None:
    """Load the Estacion wallet from port/data/wallet.json (or None)."""
    try:
        if not _WALLET_FILE.exists():
            return None
        raw = _WALLET_FILE.read_text()
        data = json.loads(raw)
        wallet = EstacionWallet.from_dict(data)
        if wallet is not None and chain_id is not None:
            cfg = active_chain()
            if wallet.network != cfg.network:
                return None
        return wallet
    except Exception:
        return None


def save_wallet(wallet: EstacionWallet) -> None:
    """Persist the wallet to port/data/wallet.json (0600-ish best effort)."""
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _WALLET_FILE.write_text(json.dumps(wallet.to_dict(), indent=2))
    try:
        os.chmod(_WALLET_FILE, 0o600)
    except OSError:
        pass


def create_wallet(network: str | None = None) -> EstacionWallet:
    """Create a wallet entry from explicitly provided values (member-gated)."""
    addr = os.environ.get("ESTACION_WALLET_ADDRESS", _EMPTY)
    key = os.environ.get("ESTACION_WALLET_PRIVATE_KEY", _EMPTY)
    network = network or active_chain().network
    if not addr or not key:
        raise ValueError("no wallet material available; operator env vars unset")
    return EstacionWallet(address=addr, network=network, private_key=key)


def wallet_from_env() -> EstacionWallet | None:
    """Load wallet from environment variables; None while the member has not
    set them. This None is the honest 'x402-not-configured' signal."""
    addr = os.environ.get("ESTACION_WALLET_ADDRESS", _EMPTY)
    key = os.environ.get("ESTACION_WALLET_PRIVATE_KEY", _EMPTY)
    network = os.environ.get("ESTACION_NETWORK") or active_chain().network
    if not addr or not key:
        return None
    return EstacionWallet(address=addr, network=network, private_key=key)

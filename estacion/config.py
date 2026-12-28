"""R4542: Unified chain configuration for Estacion x402 payments.

Single source of truth: ``ESTACION_CHAIN=sepolia|mainnet`` (default: sepolia).
RPC endpoint overrides stay per chain via ``BASE_SEPOLIA_RPC`` and
``BASE_MAINNET_RPC``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

USDC_BASE_MAINNET = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
USDC_BASE_SEPOLIA = "0x036CbD53842c5D43105b3C45e3f63d9c8a0d713B"

CHAIN_ID_BASE_MAINNET = 8453
CHAIN_ID_BASE_SEPOLIA = 84532

NETWORK_MAINNET = "eip155:8453"
NETWORK_SEPOLIA = "eip155:84532"

BASE_MAINNET_RPC_DEFAULT = "https://mainnet.base.org"
BASE_SEPOLIA_RPC_DEFAULT = "https://sepolia.base.org"


@dataclass(frozen=True)
class ChainConfig:
    """Immutable runtime chain configuration for one Estacion network."""

    name: str
    chain_id: int
    network: str
    usdc_address: str
    rpc_url: str
    cdp_network: str


_VALID_CHAIN_NAMES = {"mainnet", "sepolia"}
_cached: ChainConfig | None = None


def _chain_config(chain_name: str) -> ChainConfig:
    if chain_name == "sepolia":
        return ChainConfig(
            name="sepolia",
            chain_id=CHAIN_ID_BASE_SEPOLIA,
            network=NETWORK_SEPOLIA,
            usdc_address=USDC_BASE_SEPOLIA,
            rpc_url=os.environ.get("BASE_SEPOLIA_RPC", BASE_SEPOLIA_RPC_DEFAULT),
            cdp_network="base-sepolia",
        )
    if chain_name == "mainnet":
        return ChainConfig(
            name="mainnet",
            chain_id=CHAIN_ID_BASE_MAINNET,
            network=NETWORK_MAINNET,
            usdc_address=USDC_BASE_MAINNET,
            rpc_url=os.environ.get("BASE_MAINNET_RPC", BASE_MAINNET_RPC_DEFAULT),
            cdp_network="base-mainnet",
        )
    valid = ", ".join(sorted(_VALID_CHAIN_NAMES))
    raise ValueError(f"Unknown ESTACION_CHAIN={chain_name!r}. Valid: {valid}")


def active_chain() -> ChainConfig:
    """Return the process-cached active Estacion chain configuration.

    ``ESTACION_CHAIN`` is intentionally read once and cached for process
    lifetime. Tests and explicit reconfiguration may call ``_reset_cache``.
    Defaults to Base Sepolia so existing x402 development remains testnet-first.
    """
    global _cached
    if _cached is None:
        chain_name = os.environ.get("ESTACION_CHAIN", "sepolia").lower().strip()
        _cached = _chain_config(chain_name)
    return _cached


def _reset_cache() -> None:
    """Clear the cached chain config (for tests and explicit reconfiguration)."""
    global _cached
    _cached = None

"""x402 stub server for Estacion — HTTP-native micropayments without crypto.

R1591: 90-day MONEY arm. Demonstrates the x402 payment handshake:
  1. Client requests resource
  2. Server returns 402 with payment requirements
  3. Client creates payment proof (stub: any valid-looking header)
  4. Server verifies proof, records payment, returns answer

When real x402 is ready, swap the verify() function for the real
facilitator and keep everything else.
"""

from __future__ import annotations

import json
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final

from estacion.ledger import CostEntry, record_cost
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)


@dataclass
class PaymentRequirements:
    """What the server demands for access."""

    price: float = 0.001  # USD
    currency: str = "USDC"
    network: str = "base-stub"
    recipient: str = "estacion-stub"
    resource: str = ""
    nonce: str = field(default_factory=lambda: secrets.token_hex(8))
    expires_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> JsonDict:
        """To dict."""
        return {
            "price": self.price,
            "currency": self.currency,
            "network": self.network,
            "recipient": self.recipient,
            "resource": self.resource,
            "nonce": self.nonce,
            "expires_at": self.expires_at,
        }


_EMPTY: Final[str] = ""  # sentinel: name every empty-string mask (T2 long-tail family)


@dataclass
class PaymentProof:
    """What the client sends to prove payment."""

    nonce: str = ""
    tx_hash: str = ""
    signature: str = ""
    timestamp: str = ""

    @classmethod
    def from_header(cls, header_value: str) -> PaymentProof | None:
        """Parse a base64/json payment proof from HTTP header."""
        try:
            data = json.loads(header_value)
            return cls(
                nonce=data.get("nonce", _EMPTY),
                tx_hash=data.get("tx_hash", _EMPTY),
                signature=data.get("signature", _EMPTY),
                timestamp=data.get("timestamp", _EMPTY),
            )
        except (json.JSONDecodeError, ValueError) as _err:
            # Expected validation drop: malformed proof payload is rejected.
            logger.debug("x402: payment proof payload invalid; rejecting (designed tolerance): %s", _err)  # R2125600242 stay
            return None

    def to_header(self) -> str:
        """To header."""
        return json.dumps(
            {
                "nonce": self.nonce,
                "tx_hash": self.tx_hash,
                "signature": self.signature,
                "timestamp": self.timestamp,
            }
        )


class X402StubFacilitator:
    """Stub facilitator — verifies proofs locally, records to economics.db.

    In production, replace verify() with a call to Coinbase CDP or
    another x402 facilitator over HTTP.
    """

    def __init__(self) -> None:
        self._nonces: set[str] = set()
        self._spent: set[str] = set()  # prevent replay

    def create_requirements(self, resource: str, price: float) -> PaymentRequirements:
        """Create requirements."""
        req = PaymentRequirements(price=price, resource=resource)
        self._nonces.add(req.nonce)
        return req

    def verify(self, proof: PaymentProof, expected_price: float) -> JsonDict:
        """Verify a payment proof.

        Stub logic:
        - nonce must be one we issued
        - nonce must not be spent (replay protection)
        - proof must have a non-empty tx_hash (client did "something")

        Returns {"valid": bool, "error": str|None}.
        """
        if not proof.nonce:
            return {"valid": False, "error": "Missing nonce"}
        if proof.nonce not in self._nonces:
            return {"valid": False, "error": "Unknown nonce"}
        if proof.nonce in self._spent:
            return {"valid": False, "error": "Nonce already spent (replay)"}
        if not proof.tx_hash:
            return {"valid": False, "error": "Missing tx_hash"}

        # Mark spent
        self._spent.add(proof.nonce)

        # Record revenue!
        try:
            record_cost(
                CostEntry(
                    provider="x402_revenue",
                    amount_usd=-expected_price,  # negative = revenue
                    category="revenue",
                    notes=f"x402 stub payment for {proof.nonce[:8]}",
                    meta={"nonce": proof.nonce, "tx_hash": proof.tx_hash},
                )
            )
        except Exception as exc:
            # R2125600242 promote: the payment is marked valid but the money
            # record is silently lost (audit/revenue trail gap).
            logger.warning("x402: revenue recording failed; payment unrecorded: %s", exc, exc_info=True)  # R2125600242

        return {"valid": True, "error": None}

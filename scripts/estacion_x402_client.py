#!/usr/bin/env python3
"""x402 stub-mode payment client — ported (isomux).

Upstream this built real Sepolia payloads with the x402 SDK + eth-account
(member-gated; NOT ported). The port keeps the client-side rehearsal contract
in stub mode: given the server's 402 payment_requirements, build the
X-Payment-Proof header and complete a full round trip against the local bar.

No real settlement. The wallet env vars stay UNSET.
"""
from __future__ import annotations

import argparse
import base64
import json
import urllib.request


def build_payment_payload(requirements: dict, client_nonce: str | None = None) -> dict:
    """Build a stub x402 payment payload from the server's requirements.

    The stub contract (estacion/x402_stub.py): the proof carries the nonce the
    server issued, a non-empty tx_hash, and replays are rejected.
    """
    if not isinstance(requirements, dict) or "nonce" not in requirements:
        raise ValueError("requirements must be the stub 402 body's payment_requirements dict")
    payload = {
        "nonce": client_nonce or requirements["nonce"],
        "tx_hash": "0x" + "stub" * 16,
        "signature": "stub-signature",
        "timestamp": requirements.get("expires_at", ""),
    }
    # Must echo the server-issued nonce or verification fails.
    payload["nonce"] = requirements["nonce"]
    return payload


def proof_header(payload: dict) -> str:
    """Encode the payload as the X-Payment-Proof header value."""
    return base64.b64encode(json.dumps(payload).encode()).decode()


def parse_402(body: bytes) -> dict:
    """Extract payment_requirements from a 402 response body."""
    data = json.loads(body.decode("utf-8"))
    req = data.get("payment_requirements")
    if not req:
        raise ValueError("no payment_requirements in 402 body")
    return req


def rehearse(base_url: str, query: str = "Reply with one word: cheers") -> dict:
    """Full stub round trip: GET 402 -> build proof -> POST /answer with proof."""
    url = f"{base_url.rstrip('/')}/?q={urllib.parse.quote(query)}&mode=json"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read()
            status = resp.status
    except urllib.error.HTTPError as e:
        body = e.read()
        status = e.code
    if status == 200:
        return {"result": "free-tier answer", "answer": json.loads(body.decode())}
    if status != 402:
        raise RuntimeError(f"expected 402, got {status}: {body[:200]}")
    requirements = parse_402(body)
    payload = build_payment_payload(requirements)
    answer_url = f"{base_url.rstrip('/')}/answer"
    post = urllib.request.Request(
        answer_url,
        data=json.dumps({"query": query}).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Payment-Proof": json.dumps(payload),
        },
        method="POST",
    )
    with urllib.request.urlopen(post, timeout=120) as resp:
        answer = json.loads(resp.read().decode())
    return {"result": "stub-paid answer", "requirements": requirements, "answer": answer}


import urllib.error  # noqa: E402
import urllib.parse  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Estacion x402 stub client")
    parser.add_argument("--base", default="http://127.0.0.1:8186")
    parser.add_argument("--query", default="Reply with one word: cheers")
    args = parser.parse_args()
    out = rehearse(args.base, args.query)
    print(json.dumps(out, indent=2)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

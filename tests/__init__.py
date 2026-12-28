"""Ported test subset — estacion-port (isomux).

Covers the contracts PORT-PLAN.md locks: classifier, x402 stub (incl. replay),
health string, two-hop ticket page, honest x402 manifest while the wallet is
unset, query-length cap, and no-truncation. stdlib unittest classes plus pytest fixtures/conftest; the suite is
hermetic: temp data dir, stub lanes, ephemeral ports (see _bootstrap.py).
Run: python3 -m pytest -q   or   python3 -m unittest discover -s tests
"""

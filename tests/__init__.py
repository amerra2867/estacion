"""Ported test subset — estacion-port (isomux).

Covers the contracts PORT-PLAN.md locks: classifier, x402 stub (incl. replay),
health string, two-hop ticket page, honest x402 manifest while the wallet is
unset, query-length cap, and no-truncation. Stdlib unittest only.
Run: python3 -m unittest discover -s tests -v   (from port/)
"""

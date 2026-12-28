<!-- What changed and why -->
## Summary

## Checklist
- [ ] Tests added/updated (hermetic, no network)
- [ ] `python3 -m ruff check .` passes
- [ ] `python3 -m pytest -q` passes
- [ ] `python3 -m build` + `twine check dist/*` passes (if packaging changed)
- [ ] CHANGELOG updated (if user-visible)
- [ ] Contracts kept: two-hop ticket HTML, honest x402 404 while wallet unset, no truncation, office lore names only

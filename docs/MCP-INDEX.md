# MCP capability index — DNS-style lookup

Member directive (2026-12-28 17:31Z): *"For the marketplace, let's build an MCP
link index. For example reverse engineer anything or craft anything MCPs. If
there's a search that matches the capabilities of those we'd return a link to
it directly. Like dns style. Stuff we don't have on the marketplace we want to
still know about and redirect to them."*

## What it is

A packaged zone file that maps **capability queries** to **records** — the
bar's own surfaces (`local`), externally hosted MCP targets verified live
(`external`, `status: verified`), and registry-search fallbacks
(`status: unverified`) so a lookup for anything we do not host still resolves
as a redirect. Nothing is invented: every `verified` target was checked live
when the record was written; the fallbacks point at public registries
(smithery.ai, glama.ai, mcp.so) with the query substituted in.

## Files

| file | role |
|---|---|
| `estacion/data/mcp_index.json` | the zone (schema below) — ships in wheel+sdist (in-package data) |
| `estacion/data/mcp_index.zone` | human-readable DNS-style view of the same records |
| `estacion/mcp_index.py` | loader/validator, normalization, ranking, TTL staleness |

Zone files load through `estacion.paths.asset_path` (package-local by
construction); `ESTACION_MCP_INDEX` overrides the path for testing.

## Record schema

```json
{
  "id": "ghidra-mcp",
  "capability": "reverse engineer anything (binary reverse engineering via Ghidra)",
  "aliases": ["reverse engineer anything", "ghidra", "decompiler"],
  "summary": "LaurieWired/GhidraMCP: MCP server for Ghidra ...",
  "keywords": ["reverse engineering", "binary", "decompile"],
  "kind": "local | external",
  "url": "https://github.com/LaurieWired/GhidraMCP",
  "redirect": "https://smithery.ai/search?q={query}",   // optional; {query} substituted
  "mcp_endpoint": "stdio://estacion-mcp-bar",            // optional
  "source": "github.com/LaurieWired/GhidraMCP (verified live 2026-12-28)",
  "verified_at": "2026-12-28",
  "status": "verified | unverified",
  "ttl_days": 30
}
```

## Resolution (deterministic)

1. **tier 1** — exact normalized match on `id`, any alias, or `capability`
2. **tier 2** — prefix/token: alias or capability starts with the query (or
   the query starts with it), minimum 3 normalized chars
3. **tier 3** — keyword overlap (query tokens vs `keywords` + alias tokens)

Ties break by `(tier, -score, id)`. Normalization lowercases and collapses
non-alphanumerics to spaces, so `"Reverse-Engineer ANYTHING!!"` resolves like
`reverse engineer anything`.

## HTTP routes

| route | behaviour |
|---|---|
| `GET /mcp/index` | the whole zone as JSON (`version`, `count`, `records`) |
| `GET /mcp/resolve?q=<capability>` | `{"q", "found", "record": {...}}`; unresolvable → `404 {"found": false, "suggestions": [registry fallbacks]}` |
| `GET /mcp/<capability>` | browser → **302** `Location` to the record's `url`/`redirect`; `Accept: application/json` or `?format=json` → JSON face (`redirect_to` included); `?redirect=1` forces the 302; unknown → honest 404 (HTML or JSON) |

Examples:

```
GET /mcp/resolve?q=reverse+engineer+anything  -> found: ghidra-mcp (GhidraMCP)
GET /mcp/craft%20anything?format=json         -> found: blender-mcp
GET /mcp/web%20search?redirect=1              -> 302 https://github.com/brave/brave-search-mcp-server
```

## Seeded capabilities (all verified live 2026-12-28)

| capability family | record | target |
|---|---|---|
| reverse engineer anything | `ghidra-mcp` | LaurieWired/GhidraMCP (12.4k★) |
| craft anything (3D) | `blender-mcp` | ahujasid/blender-mcp (42.1k★) |
| browser automation | `playwright-mcp` | microsoft/playwright-mcp (41.6k★) |
| official reference servers | `mcp-reference-servers` | modelcontextprotocol/servers (93.3k★) |
| filesystem access | `filesystem-mcp` | .../servers/tree/main/src/filesystem |
| web search | `brave-search-mcp` / `tavily-mcp` / `exa-mcp` | brave / tavily-ai / exa-labs |
| any other capability | `smithery-registry` / `glama-registry` / `mcpso-registry` | registry searches (`{query}` substituted, `unverified`) |

Local records: the skills shop, the ticket door, the candy trail, the office
board drop, and the bar's MCP tool surface (`stdio://estacion-mcp-bar`).

## Hygiene

- `mcp_index.is_stale(record)` / `stale_records()` flag records whose
  `verified_at + ttl_days` has passed — re-verify and bump `verified_at`.
- A broken zone (missing file, schema violation) fails loudly
  (`FileNotFoundError` / `ValueError`) instead of resolving as empty.
- The no-absolute-paths guard (`scripts/check_no_abs_paths.py`) runs in CI;
  the zone contains URLs only, never host filesystem paths.

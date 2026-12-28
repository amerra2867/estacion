# Barkeeper: mission prompt, MCP bar tools and the free-lane agent

The barkeeper's job is to know who to ask. This page covers the optional
agent layer added on top of the classic classifier + router — all stdlib, all
free lanes, no new runtime dependencies.

## 1. Mission prompt (`estacion/barkeeper/prompt.md`)

The barkeeper's mission lives as plain text in `estacion/barkeeper/prompt.md`
inside the package (it ships in the wheel) and is resolved through
`estacion.paths.asset_path("barkeeper", "prompt.md")`, then loaded verbatim by
`estacion.barkeeper.prompt.load_mission_prompt()` (cached; call
`clear_prompt_cache()` after editing). It tells the barkeeper:

- its role: the office bar's front desk — know who to ask, use the bar tools,
  never fabricate, answer honestly;
- what the bar is: ticket door, candy-trail tables, read-only board, skills,
  A2A card, free lanes only ($0.00), honest 404 `x402-not-configured` while
  the operator wallet is unset;
- the contracts it keeps: two-hop ticket (`/bb/<id>`, reply in
  `div.assistant`), no silent truncation, office lore only, no claimed steps
  it did not take, no paid lanes;
- the reply protocol when tools are enabled: one JSON object —
  `{"tool": "<name>", "arguments": {...}}` or `{"final": "<answer>"}`.

## 2. MCP bar tools (`estacion/mcp_bar.py`)

A stdlib MCP server over JSON-RPC 2.0 on stdin/stdout (newline-delimited).
Run it directly or register it as an MCP command:

```sh
python3 -m estacion.mcp_bar     # or: estacion-mcp-bar
```

```json
{"command": "python3", "args": ["-m", "estacion.mcp_bar"]}
```

In-process, the dispatcher is directly testable:
`mcp_bar.list_tools()` returns the MCP tool descriptors and
`mcp_bar.call_tool(name, args)` returns an MCP `CallToolResult`
(`{"content": [{"type": "text", "text": "..."}], "isError": false}`).

| tool | arguments | returns |
|---|---|---|
| `classify_route` | `query` | classification + `explain_routing` (no model call) |
| `answer` | `query` | classic barkeeper answer from the free lanes |
| `create_ticket` | `query` | ticket created + answered, `/bb/<id>` URL, full reply |
| `get_ticket` | `ticket_id` (id or `/bb/<id>`) | the ticket record |
| `list_tables` | — | candy-trail tables + summary |
| `visit_table` | `table`, optional `query`, `visitor_id` | one trail hop, persisted |
| `read_board` | — | office task board read-only drop (`no-drop-yet` if absent) |
| `stats` | — | durable counters, ticket count, backends, payment mode |
| `models` | — | free backends + transparent $0.00 costs |

Protocol notes: `initialize`, `ping`, `tools/list`, `tools/call` and the
`notifications/*` messages are handled; unknown methods answer `-32601`,
unknown tools / invalid arguments answer `-32602` (JSON-RPC errors), and
tool-level failures (ticket/table not found, unreadable board) come back as
`isError: true` content so the caller can recover. `create_ticket` writes to
the same SQLite store (`tickets` table) the HTTP server uses, so `GET /bb/<id>`
serves the same answer in `div.assistant`; `read_board` reads the same drop as
`GET /board`. Both tickets and the board drop respect the server's data dir.

## 3. Free-lane agent runner (`estacion/barkeeper/agent.py`)

Off by default — existing behaviour is unchanged:

```sh
ESTACION_BARKEEPER=classic   # default: classifier + router (exactly as before)
ESTACION_BARKEEPER=agent     # free-lane tool-using barkeeper, classic fallback
```

Agent mode is wired into `POST /answer`, the synchronous JSON face of
`GET /?q=...&mode=json`, and the ticket worker (`GET /?q=` + `/bb/<id>`).

How one run works:

1. Each step sends the mission prompt as the system text plus the bar tool
   schemas, the visitor query and the transcript so far through a **free lane
   only**: `pollinations`, then `opencode-free`. The offline `local` lane is
   never passed in as a model lane and no paid lane is ever called.
2. The model replies with one JSON object. A `{"tool", "arguments"}` object is
   dispatched through `mcp_bar.call_tool`; tool errors are fed back to the
   model so it can recover. A `{"final"}` object (or plain prose) ends the run.
3. The loop is bounded: **at most 4 tool steps**. Lane failure, empty replies,
   the step limit or any unexpected error falls back to the classic router;
   the result keeps the classic reply and records
   `routing_notes="Barkeeper agent fallback (<reason>); …"` plus
   `meta.agent_fallback=true` and `meta.agent_fallback_reason`. An agent
   answer is a normal `RouterResult` with `backend="agent:<lane>"`,
   `cost_usd=0.0`, `meta.agent=true`, `meta.agent_steps`,
   `meta.agent_tools`, `meta.agent_lane`.

`backends.chat_completion(..., system=...)` carries the mission prompt as a
system message and the full user text (no slicing) for the agent path; the
legacy single-prompt calls keep their existing behaviour.

## 4. Tests

```sh
python3 -m pytest -q tests/test_mcp_bar.py tests/test_barkeeper_agent.py
```

Both files are hermetic: scripted lane calls, a no-lane fake router, temporary
data dirs and an ephemeral-port server for the wiring check — no network, no
fixed ports.

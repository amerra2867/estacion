#!/usr/bin/env python3
"""estacion.mcp_bar — stdlib MCP (Model Context Protocol) stdio server for the bar.

Exposes the Estacion bar's clean tool set to MCP clients over JSON-RPC 2.0 on
stdin/stdout (newline-delimited messages, MCP stdio transport). Python stdlib
only: the protocol layer, dispatcher and every tool need no third-party runtime.

Tools (backed by the existing estacion modules and store):
  classify_route  explain classification + routing for a query (no model call)
  answer          barkeeper answer from the free lanes (classic router path)
  create_ticket   open a ticket and answer it via the free lanes (two-hop store)
  get_ticket      read a ticket back (same record as GET /bb/<id>)
  list_tables     candy-trail tables summary
  visit_table     visit a candy-trail table (one hop)
  read_board      read-only office task board drop
  stats           durable bar counters
  models          free lanes and their transparent $0.00 costs

In-process use: ``list_tools()`` and ``call_tool(name, args)``.
CLI: ``python3 -m estacion.mcp_bar`` (or ``estacion-mcp-bar``).
"""
from __future__ import annotations

import copy
import json
import logging
import sys
from collections.abc import Callable
from importlib import metadata as _pkg_metadata
from pathlib import Path
from typing import Any, TextIO

from estacion import trail_store
from estacion.router import EstacionRouter
from estacion.shared_types import JsonDict

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"


def _package_version() -> str:
    """Installed version from package metadata so the MCP surface never drifts."""
    try:
        return _pkg_metadata.version("estacion-bar")
    except Exception:  # pragma: no cover - bare checkout without install
        return "0.0.0-dev"


SERVER_INFO: JsonDict = {"name": "estacion-bar", "version": _package_version()}


class UnknownToolError(KeyError):
    """A tools/call named a tool this server does not expose."""


class InvalidArgumentsError(ValueError):
    """Tool arguments failed the tool's own JSON Schema (protocol error)."""


class ToolError(Exception):
    """A tool ran and reported an honest failure (returned as isError content)."""


_ROUTER: EstacionRouter | None = None


def _router() -> EstacionRouter:
    global _ROUTER
    if _ROUTER is None:
        _ROUTER = EstacionRouter()
    return _ROUTER


def _data_dir() -> Path:
    """The bar's store directory, shared with the HTTP server (lazy import)."""
    from estacion import server as srv

    return srv._DATA_DIR


# ------------------------------------------------------------- arguments ----

_TYPE_NAMES = {
    "string": "string",
    "boolean": "boolean",
    "integer": "integer",
    "number": "number",
    "object": "object",
    "array": "array",
}


def _type_ok(value: Any, type_name: str) -> bool:
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "array":
        return isinstance(value, list)
    return True


def _validate_args(schema: JsonDict, args: Any) -> None:
    if not isinstance(args, dict):
        raise InvalidArgumentsError("arguments must be a JSON object")
    props: JsonDict = schema.get("properties", {})
    for required in schema.get("required", []):
        if required not in args:
            raise InvalidArgumentsError(f"missing required argument: {required}")
    if schema.get("additionalProperties") is False:
        extra = sorted(set(args) - set(props))
        if extra:
            raise InvalidArgumentsError(f"unknown argument(s): {', '.join(extra)}")
    for name, value in args.items():
        spec = props.get(name)
        if not isinstance(spec, dict):
            continue
        type_name = spec.get("type")
        if isinstance(type_name, str) and type_name in _TYPE_NAMES and value is not None:
            if not _type_ok(value, type_name):
                raise InvalidArgumentsError(
                    f"argument '{name}' must be of type {type_name}"
                )


def _query_arg(args: JsonDict) -> str:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolError("query must be a non-empty string")
    from estacion import server as srv

    if len(query) > srv.MAX_QUERY_LENGTH:
        raise ToolError(f"query too long (max {srv.MAX_QUERY_LENGTH} chars)")
    return query


# ---------------------------------------------------------------- tools ----

def _tool_classify_route(args: JsonDict) -> JsonDict:
    """Explain classification + routing for a query without calling a model."""
    return _router().explain_routing(_query_arg(args))


def _tool_answer(args: JsonDict) -> JsonDict:
    """Classic barkeeper answer: free lanes only, markup transparent."""
    result = _router().answer(_query_arg(args))
    data = result.to_dict()
    data["meta"] = dict(result.meta or {})
    return data


def _tool_create_ticket(args: JsonDict) -> JsonDict:
    """Create a ticket in the bar's store and answer it on the free lanes."""
    query = _query_arg(args)
    from estacion import server as srv
    from estacion.analytics import mark_backend

    ticket_id = srv._create_ticket(query, source="mcp")
    result = _router().answer(query)
    srv._set_ticket_answer(ticket_id, result.reply, result.backend)
    mark_backend(query, result.backend)
    ticket = srv._get_ticket(ticket_id)
    if ticket is None:  # defensive: the row was just written
        raise ToolError("ticket store did not return the new ticket")
    return {
        "ticket_id": ticket["id"],
        **ticket,
        "url": f"/bb/{ticket['id']}",
        "routing_notes": result.routing_notes,
    }


def _normalize_ticket_id(raw: str) -> str:
    tid = raw.strip()
    if "/bb/" in tid:
        tid = tid.split("/bb/", 1)[1]
    return tid.strip("/").split("?", 1)[0].split("#", 1)[0]


def _tool_get_ticket(args: JsonDict) -> JsonDict:
    raw = args.get("ticket_id")
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidArgumentsError("ticket_id must be a non-empty string")
    ticket_id = _normalize_ticket_id(raw)
    if not ticket_id:
        raise InvalidArgumentsError("ticket_id must be a non-empty string")
    from estacion import server as srv

    ticket = srv._get_ticket(ticket_id)
    if ticket is None:
        raise ToolError(f"ticket not found: {ticket_id}")
    return {**ticket, "url": f"/bb/{ticket['id']}"}


def _tool_list_tables(args: JsonDict) -> JsonDict:
    trail = trail_store.load_or_default()
    return {
        "tables": [trail.tables[name].to_dict() for name in sorted(trail.tables)],
        "summary": trail.summary(),
    }


def _tool_visit_table(args: JsonDict) -> JsonDict:
    name = args.get("table")
    if not isinstance(name, str) or not name.strip():
        raise InvalidArgumentsError("table must be a non-empty string")
    trail = trail_store.load_or_default()
    page = trail.visit(
        name,
        query=args.get("query") or "",
        visitor_id=args.get("visitor_id") or "",
    )
    if page is None:
        available = ", ".join(sorted(trail.tables))
        raise ToolError(f"table not found: {name}; available: {available}")
    trail_store.save(trail)
    return page


def _tool_read_board(args: JsonDict) -> JsonDict:
    drop = _data_dir() / "board.json"
    if not drop.exists():
        return {
            "source": "office task board (read-only drop)",
            "status": "no-drop-yet",
            "detail": "an agent turn must run scripts/taskboard_sync.py to produce data/board.json",
        }
    try:
        return json.loads(drop.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ToolError(f"board drop unreadable: {exc}") from exc


def _ticket_count() -> int:
    from estacion import server as srv

    conn = srv._ticket_db()
    try:
        row = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _tool_stats(args: JsonDict) -> JsonDict:
    from estacion.analytics import query_counts

    return {
        "service": "estacion",
        "payment_mode": "stub-shadow",
        "free_lanes_only": True,
        "durable": query_counts(),
        "tickets_total": _ticket_count(),
        "backends": _router().list_backends(),
    }


def _tool_models(args: JsonDict) -> JsonDict:
    backends = _router().list_backends()
    free_lanes = [
        name
        for name, info in backends.items()
        if info.get("cost_per_1k_usd") == 0.0 and name != "local"
    ]
    return {
        "backends": backends,
        "free_lanes": free_lanes,
        "offline_lane": "local",
        "note": "all lanes are free ($0.00); the local lane is the honest offline fallback, not a model",
    }


_NO_ARGS: JsonDict = {"type": "object", "properties": {}, "additionalProperties": False}

_TOOL_SPECS: dict[str, JsonDict] = {
    "classify_route": {
        "name": "classify_route",
        "description": (
            "Explain how the bar classifies and routes a visitor query (5 query "
            "types, free-lane preference order, transparent $0.00 cost + 20% "
            "markup). Makes no model call."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Visitor query to classify and explain."},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": _tool_classify_route,
    },
    "answer": {
        "name": "answer",
        "description": (
            "Ask the classic barkeeper for an answer: classifies the query, calls "
            "the free lanes only (pollinations, opencode-free, honest offline "
            "fallback) and returns reply, backend, routing notes and cost."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Visitor question to answer."},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": _tool_answer,
    },
    "create_ticket": {
        "name": "create_ticket",
        "description": (
            "Create a two-hop ticket in the bar's store and answer it on the free "
            "lanes. Returns the ticket id, /bb/<id> URL, status and full reply."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Visitor question for the ticket."},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": _tool_create_ticket,
    },
    "get_ticket": {
        "name": "get_ticket",
        "description": "Read a ticket back from the bar's store (id or /bb/<id> URL).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string", "description": "Ticket id or /bb/<id> URL."},
            },
            "required": ["ticket_id"],
            "additionalProperties": False,
        },
        "handler": _tool_get_ticket,
    },
    "list_tables": {
        "name": "list_tables",
        "description": "List the candy-trail tables with visit counts and the trail summary.",
        "inputSchema": _NO_ARGS,
        "handler": _tool_list_tables,
    },
    "visit_table": {
        "name": "visit_table",
        "description": (
            "Visit one candy-trail table (one hop): returns its page and links, "
            "records the visit and persists the trail."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "Table name, e.g. lobby."},
                "query": {"type": "string", "description": "Optional context recorded with the visit."},
                "visitor_id": {"type": "string", "description": "Optional visitor identifier."},
            },
            "required": ["table"],
            "additionalProperties": False,
        },
        "handler": _tool_visit_table,
    },
    "read_board": {
        "name": "read_board",
        "description": "Read the office task board's read-only drop (honest no-drop-yet if absent).",
        "inputSchema": _NO_ARGS,
        "handler": _tool_read_board,
    },
    "stats": {
        "name": "stats",
        "description": "Durable bar counters, ticket count, free backends and payment mode.",
        "inputSchema": _NO_ARGS,
        "handler": _tool_stats,
    },
    "models": {
        "name": "models",
        "description": "List the free backends with their transparent costs (all $0.00).",
        "inputSchema": _NO_ARGS,
        "handler": _tool_models,
    },
}


def list_tools() -> list[JsonDict]:
    """MCP tools/list payload: public descriptors only (no handlers)."""
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "inputSchema": copy.deepcopy(spec["inputSchema"]),
        }
        for spec in _TOOL_SPECS.values()
    ]


def call_tool(name: str, args: JsonDict | None = None) -> JsonDict:
    """Run one tool by name and return an MCP CallToolResult dict.

    Raises ``UnknownToolError`` for an unknown tool and ``InvalidArgumentsError``
    for arguments that fail the tool's schema. Tool-level failures (not found,
    unreadable store) come back as ``{"content": [...], "isError": True}``.
    """
    spec = _TOOL_SPECS.get(name)
    if spec is None:
        raise UnknownToolError(name)
    payload: JsonDict = {} if args is None else args
    _validate_args(spec["inputSchema"], payload)
    handler: Callable[[JsonDict], Any] = spec["handler"]
    try:
        result = handler(payload)
    except ToolError as exc:
        return {
            "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
            "isError": True,
        }
    except InvalidArgumentsError:
        raise
    except Exception as exc:  # unexpected tool failure: report, do not crash the server
        logger.exception("estacion-mcp-bar: tool %s failed", name)
        return {
            "content": [
                {"type": "text", "text": json.dumps({"error": f"internal error: {exc}"}, ensure_ascii=False)}
            ],
            "isError": True,
        }
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "isError": False}


# ------------------------------------------------------- JSON-RPC / MCP -----

def _result(req_id: Any, result: Any) -> JsonDict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id: Any, code: int, message: str, data: Any = None) -> JsonDict:
    error: JsonDict = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": error}


class McpBarServer:
    """Stateless JSON-RPC 2.0 / MCP message handler for the bar tools."""

    def handle_message(self, message: Any) -> JsonDict | None:
        """Handle one decoded JSON-RPC message; None means no reply (notification)."""
        if not isinstance(message, dict):
            return _error(None, -32600, "Invalid Request")
        is_notification = "id" not in message
        req_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            return None if is_notification else _error(req_id, -32600, "Invalid Request")

        response: JsonDict | None
        if method == "initialize":
            params = message.get("params")
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            version = requested if isinstance(requested, str) and requested else PROTOCOL_VERSION
            response = _result(
                req_id,
                {
                    "protocolVersion": version,
                    "capabilities": {"tools": {}},
                    "serverInfo": dict(SERVER_INFO),
                },
            )
        elif method in ("notifications/initialized", "notifications/cancelled"):
            response = None
        elif method == "ping":
            response = _result(req_id, {})
        elif method == "tools/list":
            response = _result(req_id, {"tools": list_tools()})
        elif method == "tools/call":
            params = message.get("params")
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                response = _error(req_id, -32602, "Invalid params: name is required")
            else:
                name = params["name"]
                args = params.get("arguments")
                if args is None:
                    args = {}
                try:
                    call_result = call_tool(name, args)
                except UnknownToolError:
                    response = _error(req_id, -32602, f"Unknown tool: {name}")
                except InvalidArgumentsError as exc:
                    response = _error(req_id, -32602, f"Invalid params: {exc}")
                except Exception as exc:
                    logger.exception("estacion-mcp-bar: tools/call %s crashed", name)
                    response = _error(req_id, -32603, f"Internal error: {exc}")
                else:
                    response = _result(req_id, call_result)
        else:
            response = _error(req_id, -32601, f"Method not found: {method}")

        if is_notification:
            return None
        return response

    def handle_line(self, line: str) -> str | None:
        """Handle one transport line; return the JSON reply line or None."""
        text = line.strip()
        if not text:
            return None
        try:
            message = json.loads(text)
        except json.JSONDecodeError as exc:
            return json.dumps(_error(None, -32700, f"Parse error: {exc}"))
        if isinstance(message, list):
            replies = [r for r in (self.handle_message(item) for item in message) if r is not None]
            return json.dumps(replies, ensure_ascii=False) if replies else None
        response = self.handle_message(message)
        return json.dumps(response, ensure_ascii=False) if response is not None else None


def serve_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    """Serve MCP over newline-delimited JSON-RPC on stdin/stdout until EOF."""
    inp = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    server = McpBarServer()
    for line in inp:
        reply = server.handle_line(line)
        if reply is not None:
            out.write(reply + "\n")
            out.flush()


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    logger.info("estacion-mcp-bar: stdio MCP server ready (%d tools)", len(_TOOL_SPECS))
    serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

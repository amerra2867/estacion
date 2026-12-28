"""Hermetic tests for estacion.mcp_bar.

Covers the tool dispatcher, JSON-RPC/MCP protocol layer, ticket + ordinary
store tools (temp data dirs only) and the stdio transport. No network calls,
no fixed ports, no third-party dependencies.
"""
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from importlib import metadata
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import estacion.server as srv  # noqa: E402
from estacion import analytics, mcp_bar, trail_store  # noqa: E402
from estacion.router import EstacionRouter, RouterResult  # noqa: E402

LONG_REPLY = ("Estacion answer line with everything kept in full. " * 90).strip()
TOOL_NAMES = {
    "classify_route",
    "answer",
    "create_ticket",
    "get_ticket",
    "list_tables",
    "visit_table",
    "read_board",
    "stats",
    "models",
}


class FakeRouter(EstacionRouter):
    """No-lane router stand-in: records queries and returns a canned reply."""

    def __init__(self, reply=LONG_REPLY, backend="pollinations", fail=False):
        super().__init__()
        self.reply = reply
        self.backend = backend
        self.fail = fail
        self.calls = []

    def answer(self, query, timeout=30.0):
        if self.fail:
            raise RuntimeError("lane down")
        self.calls.append(query)
        qtype, _ = self.classifier.classify_with_score(query)
        return RouterResult(
            query=query,
            query_type=qtype,
            reply=self.reply,
            backend=self.backend,
            model=self.backend,
            cost_usd=0.0,
            markup_usd=0.0,
            total_usd=0.0,
            routing_notes=f"Routed {qtype.value} -> {self.backend}/{self.backend}.",
            meta={"latency_ms": 0.0, "fallbacks": 0},
        )


class TempStore:
    """Point the bar's store at a temp dir and swap in a fake router."""

    def __init__(self, router=None):
        self.router = router or FakeRouter()
        self._tmp = None
        self._patches = []

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        d = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(srv, "_DATA_DIR", d),
            mock.patch.object(srv, "_DB_FILE", d / "estacion.db"),
            mock.patch.object(analytics, "_DATA_DIR", d),
            mock.patch.object(analytics, "_DB_FILE", d / "estacion.db"),
            mock.patch.object(trail_store, "TRAIL_FILE", d / "trail.json"),
            mock.patch.object(mcp_bar, "_ROUTER", self.router),
        ]
        for patch in self._patches:
            patch.start()
        self.dir = d
        return self

    def __exit__(self, *exc):
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()
        return False


def payload(result):
    assert result["isError"] is False, result
    return json.loads(result["content"][0]["text"])


def error_payload(result):
    assert result["isError"] is True, result
    return json.loads(result["content"][0]["text"])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = mcp_bar.McpBarServer()

    def _rpc(self, method, params=None, req_id=1):
        msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        return self.server.handle_message(msg)

    def test_initialize(self):
        resp = self._rpc(
            "initialize",
            {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
        )
        self.assertEqual(resp["jsonrpc"], "2.0")
        self.assertEqual(resp["id"], 1)
        result = resp["result"]
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["serverInfo"]["name"], "estacion-bar")

    def test_initialize_echoes_requested_version(self):
        resp = self._rpc("initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(resp["result"]["protocolVersion"], "2025-06-18")

    def test_server_info_version_comes_from_package_metadata(self):
        try:
            expected = metadata.version("estacion-bar")
        except metadata.PackageNotFoundError:
            expected = "0.0.0-dev"
        self.assertEqual(mcp_bar.SERVER_INFO["version"], expected)
        resp = self._rpc("initialize", {"protocolVersion": "2024-11-05"})
        self.assertEqual(resp["result"]["serverInfo"]["version"], expected)

    def test_package_version_reads_metadata_and_falls_back(self):
        with mock.patch.object(mcp_bar._pkg_metadata, "version", return_value="9.9.9") as fake:
            self.assertEqual(mcp_bar._package_version(), "9.9.9")
            fake.assert_called_once_with("estacion-bar")
        with mock.patch.object(mcp_bar._pkg_metadata, "version", side_effect=metadata.PackageNotFoundError):
            self.assertEqual(mcp_bar._package_version(), "0.0.0-dev")

    def test_no_hardcoded_package_version_literal(self):
        source = Path(mcp_bar.__file__).read_text(encoding="utf-8")
        self.assertNotIn('"0.2.0"', source)
        self.assertNotIn("'0.2.0'", source)

    def test_notifications_get_no_reply(self):
        msg = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        self.assertIsNone(self.server.handle_message(msg))
        self.assertIsNone(self.server.handle_line(json.dumps(msg)))

    def test_tools_list(self):
        resp = self._rpc("tools/list")
        tools = resp["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOL_NAMES)
        for tool in tools:
            self.assertIsInstance(tool["description"], str)
            self.assertTrue(tool["description"])
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertNotIn("handler", tool)

    def test_list_tools_returns_a_copy(self):
        first = mcp_bar.list_tools()
        first[0]["description"] = "mutated"
        second = mcp_bar.list_tools()
        self.assertNotEqual(second[0]["description"], "mutated")

    def test_ping(self):
        self.assertEqual(self._rpc("ping")["result"], {})

    def test_unknown_method(self):
        resp = self._rpc("does/not/exist")
        self.assertEqual(resp["error"]["code"], -32601)

    def test_tools_call_unknown_tool(self):
        resp = self._rpc("tools/call", {"name": "nope", "arguments": {}})
        self.assertEqual(resp["error"]["code"], -32602)
        self.assertIn("Unknown tool", resp["error"]["message"])

    def test_tools_call_invalid_params(self):
        resp = self._rpc("tools/call", {"arguments": {}})
        self.assertEqual(resp["error"]["code"], -32602)
        resp = self._rpc("tools/call", {"name": "answer", "arguments": {}})
        self.assertEqual(resp["error"]["code"], -32602)
        resp = self._rpc("tools/call", {"name": "answer", "arguments": {"query": 5}})
        self.assertEqual(resp["error"]["code"], -32602)
        resp = self._rpc("tools/call", {"name": "answer", "arguments": {"query": "x", "extra": 1}})
        self.assertEqual(resp["error"]["code"], -32602)

    def test_parse_error_line(self):
        reply = self.server.handle_line("{not json")
        parsed = json.loads(reply)
        self.assertEqual(parsed["error"]["code"], -32700)
        self.assertIsNone(parsed["id"])

    def test_invalid_request_message(self):
        self.assertEqual(self.server.handle_message("nope")["error"]["code"], -32600)
        self.assertEqual(self.server.handle_message({"jsonrpc": "2.0", "id": 9})["error"]["code"], -32600)

    def test_handle_line_round_trip(self):
        line = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list"})
        parsed = json.loads(self.server.handle_line(line))
        self.assertEqual(parsed["id"], 7)
        self.assertEqual(len(parsed["result"]["tools"]), len(TOOL_NAMES))

    def test_batch_lines(self):
        batch = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        replies = json.loads(self.server.handle_line(json.dumps(batch)))
        self.assertEqual([r["id"] for r in replies], [1, 2])

    def test_serve_stdio(self):
        lines = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            ]
        ) + "\n"
        out = io.StringIO()
        mcp_bar.serve_stdio(io.StringIO(lines), out)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2])
        self.assertEqual(len(replies[1]["result"]["tools"]), len(TOOL_NAMES))

    def test_module_entry_serves_stdio_in_subprocess(self):
        payload_in = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            ]
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "estacion.mcp_bar"],
            input=payload_in,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2])
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, TOOL_NAMES)


class ToolTests(unittest.TestCase):
    def test_list_tools_names(self):
        self.assertEqual({t["name"] for t in mcp_bar.list_tools()}, TOOL_NAMES)

    def test_call_tool_unknown_raises(self):
        with self.assertRaises(mcp_bar.UnknownToolError):
            mcp_bar.call_tool("nope", {})

    def test_call_tool_invalid_args_raises(self):
        with self.assertRaises(mcp_bar.InvalidArgumentsError):
            mcp_bar.call_tool("answer", {})

    def test_classify_route(self):
        with TempStore() as store:
            result = mcp_bar.call_tool("classify_route", {"query": "write a python function to sort a list"})
            data = payload(result)
            self.assertEqual(data["classified_type"], "code")
            self.assertEqual(data["selected_backend"], "opencode-free")
            self.assertEqual(data["total_usd"], 0.0)
            self.assertEqual(data["markup_usd"], 0.0)
            self.assertEqual(store.router.calls, [])  # no backend call

    def test_answer_full_reply_and_cost(self):
        with TempStore() as store:
            result = mcp_bar.call_tool("answer", {"query": "what is the office?"})
            data = payload(result)
            self.assertEqual(data["reply"], LONG_REPLY)  # nothing truncated
            self.assertEqual(data["backend"], "pollinations")
            self.assertEqual(data["cost_usd"], 0.0)
            self.assertEqual(data["total_usd"], 0.0)
            self.assertIn("routing_notes", data)
            self.assertEqual(store.router.calls, ["what is the office?"])

    def test_answer_rejects_empty_and_overlong_queries(self):
        with TempStore():
            empty = mcp_bar.call_tool("answer", {"query": "   "})
            self.assertTrue(empty["isError"])
            self.assertIn("non-empty", error_payload(empty)["error"])
            too_long = mcp_bar.call_tool("answer", {"query": "x" * (srv.MAX_QUERY_LENGTH + 1)})
            self.assertTrue(too_long["isError"])
            self.assertIn("query too long", error_payload(too_long)["error"])

    def test_create_and_get_ticket(self):
        with TempStore() as store:
            created = payload(mcp_bar.call_tool("create_ticket", {"query": "what is the bar?"}))
            ticket_id = created["ticket_id"]
            self.assertEqual(len(ticket_id), 12)
            self.assertEqual(created["id"], ticket_id)
            self.assertEqual(created["status"], "answered")
            self.assertEqual(created["reply"], LONG_REPLY)  # stored/returned in full
            self.assertEqual(created["backend"], "pollinations")
            self.assertEqual(created["url"], f"/bb/{ticket_id}")
            self.assertIn("Routed factual", created["routing_notes"])
            self.assertEqual(store.router.calls, ["what is the bar?"])

            # the shared sqlite ticket store has the same record
            row = srv._get_ticket(ticket_id)
            self.assertEqual(row["reply"], LONG_REPLY)
            self.assertEqual(row["status"], "answered")
            # the query log kept the full text and backfilled the backend
            conn = sqlite3.connect(store.dir / "estacion.db")
            try:
                q, backend = conn.execute(
                    "SELECT query, backend FROM estacion_queries WHERE query=?", ("what is the bar?",)
                ).fetchone()
            finally:
                conn.close()
            self.assertEqual(q, "what is the bar?")
            self.assertEqual(backend, "pollinations")

            by_id = payload(mcp_bar.call_tool("get_ticket", {"ticket_id": ticket_id}))
            self.assertEqual(by_id["reply"], LONG_REPLY)
            by_url = payload(mcp_bar.call_tool("get_ticket", {"ticket_id": f"/bb/{ticket_id}"}))
            self.assertEqual(by_url["id"], ticket_id)
            by_full_url = payload(
                mcp_bar.call_tool("get_ticket", {"ticket_id": f"http://127.0.0.1:8186/bb/{ticket_id}?x=1"})
            )
            self.assertEqual(by_full_url["id"], ticket_id)

    def test_get_ticket_missing_is_tool_error(self):
        with TempStore():
            missing = mcp_bar.call_tool("get_ticket", {"ticket_id": "deadbeef0000"})
            self.assertTrue(missing["isError"])
            self.assertIn("ticket not found", error_payload(missing)["error"])

    def test_create_ticket_answers_logged_tickets(self):
        with TempStore() as store:
            a = payload(mcp_bar.call_tool("create_ticket", {"query": "first query"}))["ticket_id"]
            b = payload(mcp_bar.call_tool("create_ticket", {"query": "second query"}))["ticket_id"]
            self.assertNotEqual(a, b)
            self.assertEqual(len(store.router.calls), 2)

    def test_list_and_visit_tables(self):
        with TempStore() as store:
            listing = payload(mcp_bar.call_tool("list_tables", {}))
            names = {t["name"] for t in listing["tables"]}
            self.assertIn("lobby", names)
            self.assertIn("summary", listing)
            before = listing["summary"]["total_visits"]

            page = payload(
                mcp_bar.call_tool("visit_table", {"table": "lobby", "query": "hello bar", "visitor_id": "v-test"})
            )
            self.assertEqual(page["table"], "lobby")
            self.assertTrue(page["contribution_made"])
            self.assertGreaterEqual(page["visit_count"], 1)
            self.assertTrue(store.dir.joinpath("trail.json").exists())

            page2 = payload(mcp_bar.call_tool("visit_table", {"table": "lobby"}))
            self.assertEqual(page2["visit_count"], page["visit_count"] + 1)
            after = payload(mcp_bar.call_tool("list_tables", {}))["summary"]["total_visits"]
            self.assertEqual(after, before + 2)

    def test_visit_missing_table_is_tool_error(self):
        with TempStore():
            missing = mcp_bar.call_tool("visit_table", {"table": "no-such-table"})
            self.assertTrue(missing["isError"])
            err = error_payload(missing)["error"]
            self.assertIn("table not found", err)
            self.assertIn("lobby", err)

    def test_read_board(self):
        with TempStore() as store:
            empty = payload(mcp_bar.call_tool("read_board", {}))
            self.assertEqual(empty["status"], "no-drop-yet")
            (store.dir / "board.json").write_text(json.dumps({"tasks": [{"id": "t-1"}]}))
            board = payload(mcp_bar.call_tool("read_board", {}))
            self.assertEqual(board, {"tasks": [{"id": "t-1"}]})
            (store.dir / "board.json").write_text("{broken")
            bad = mcp_bar.call_tool("read_board", {})
            self.assertTrue(bad["isError"])
            self.assertIn("unreadable", error_payload(bad)["error"])

    def test_stats(self):
        with TempStore() as store:
            mcp_bar.call_tool("create_ticket", {"query": "stats query"})
            data = payload(mcp_bar.call_tool("stats", {}))
            self.assertEqual(data["service"], "estacion")
            self.assertEqual(data["payment_mode"], "stub-shadow")
            self.assertTrue(data["free_lanes_only"])
            self.assertEqual(data["tickets_total"], 1)
            self.assertEqual(data["durable"]["queries_total_durable"], 1)
            self.assertIn("pollinations", data["backends"])
            self.assertEqual(store.router.calls, ["stats query"])

    def test_models(self):
        with TempStore():
            data = payload(mcp_bar.call_tool("models", {}))
            self.assertIn("pollinations", data["backends"])
            self.assertIn("opencode-free", data["free_lanes"])
            self.assertNotIn("local", data["free_lanes"])
            for info in data["backends"].values():
                self.assertEqual(info["cost_per_1k_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()

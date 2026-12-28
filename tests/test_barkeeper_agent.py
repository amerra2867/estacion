"""Hermetic tests for the barkeeper mission prompt, free-lane agent runner,
classic fallback and the server wiring (POST /answer in agent mode).

No network calls: lane calls are scripted and the router is a no-lane stand-in.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import estacion.server as srv  # noqa: E402
from estacion import analytics  # noqa: E402
from estacion.backends import BackendError  # noqa: E402
from estacion.barkeeper import agent as agent_mod  # noqa: E402
from estacion.barkeeper.prompt import (  # noqa: E402
    clear_prompt_cache,
    load_mission_prompt,
    prompt_path,
)
from estacion.paths import asset_path  # noqa: E402
from estacion.router import EstacionRouter, RouterResult  # noqa: E402


class FakeRouter(EstacionRouter):
    """Router stand-in: real classifier, canned answer, no lane calls."""

    def __init__(self, reply="classic reply"):
        super().__init__()
        self.reply = reply
        self.calls = []

    def answer(self, query, timeout=30.0):
        self.calls.append(query)
        qtype, _ = self.classifier.classify_with_score(query)
        return RouterResult(
            query=query,
            query_type=qtype,
            reply=self.reply,
            backend="local",
            model="local",
            cost_usd=0.0,
            markup_usd=0.0,
            total_usd=0.0,
            routing_notes="Routed factual -> local/local.",
            meta={"latency_ms": 0.0, "fallbacks": 0},
        )


def scripted(replies, seen=None):
    """Build a fake lane_call that returns (or raises) the given replies in order."""
    state = {"i": 0}

    def lane_call(lane, system, user):
        if seen is not None:
            seen.append({"lane": lane, "system": system, "user": user})
        idx = state["i"]
        state["i"] += 1
        reply = replies[idx] if idx < len(replies) else replies[-1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    return lane_call


class PromptTests(unittest.TestCase):
    def test_prompt_file_loads_verbatim(self):
        clear_prompt_cache()
        text = load_mission_prompt()
        self.assertTrue(text.strip())
        self.assertEqual(prompt_path(), asset_path("barkeeper", "prompt.md"))
        self.assertEqual(prompt_path().name, "prompt.md")
        self.assertTrue(prompt_path().exists())
        self.assertEqual(text, prompt_path().read_text(encoding="utf-8"))

    def test_prompt_states_role_and_contracts(self):
        text = load_mission_prompt()
        for phrase in [
            "barkeeper of Estacion",
            "Free lanes only",
            "Never fabricate",
            "Two-hop ticket",
            "div.assistant",
            "x402",
            "No silent truncation",
            "Office lore only",
            '{"tool"',
            '{"final"',
        ]:
            self.assertIn(phrase, text)
        lowered = text.lower()
        for banned in ["soma", "#body", "mentation", "organ"]:
            self.assertNotIn(banned, lowered)


class ModeTests(unittest.TestCase):
    def test_default_is_classic(self):
        self.assertEqual(agent_mod.barkeeper_mode({}), "classic")
        self.assertEqual(agent_mod.barkeeper_mode({"ESTACION_BARKEEPER": ""}), "classic")
        self.assertEqual(agent_mod.barkeeper_mode({"ESTACION_BARKEEPER": "classic"}), "classic")

    def test_agent_mode_parsing(self):
        self.assertEqual(agent_mod.barkeeper_mode({"ESTACION_BARKEEPER": "agent"}), "agent")
        self.assertEqual(agent_mod.barkeeper_mode({"ESTACION_BARKEEPER": " AGENT "}), "agent")
        self.assertEqual(agent_mod.barkeeper_mode({"ESTACION_BARKEEPER": "other"}), "classic")

    def test_env_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ESTACION_BARKEEPER", None)
            self.assertEqual(agent_mod.barkeeper_mode(), "classic")
        with mock.patch.dict(os.environ, {"ESTACION_BARKEEPER": "agent"}):
            self.assertEqual(agent_mod.barkeeper_mode(), "agent")

    def test_free_lanes_are_free_and_never_local(self):
        lanes = agent_mod.free_lanes()
        self.assertEqual(lanes, ["pollinations", "opencode-free"])
        self.assertNotIn("local", lanes)


class ParseDecisionTests(unittest.TestCase):
    def test_tool_call(self):
        parsed = agent_mod.parse_decision('{"tool": "classify_route", "arguments": {"query": "x"}}')
        self.assertEqual(parsed, ("tool", ("classify_route", {"query": "x"})))

    def test_tool_call_without_arguments_becomes_empty_dict(self):
        parsed = agent_mod.parse_decision('{"tool": "list_tables"}')
        self.assertEqual(parsed, ("tool", ("list_tables", {})))
        parsed = agent_mod.parse_decision('{"tool": "list_tables", "arguments": null}')
        self.assertEqual(parsed, ("tool", ("list_tables", {})))

    def test_final_and_answer_keys(self):
        self.assertEqual(agent_mod.parse_decision('{"final": "hello"}'), ("final", "hello"))
        self.assertEqual(agent_mod.parse_decision('{"answer": "hi"}'), ("final", "hi"))

    def test_fenced_json(self):
        text = '```json\n{"final": "fenced answer"}\n```'
        self.assertEqual(agent_mod.parse_decision(text), ("final", "fenced answer"))

    def test_json_inside_prose(self):
        text = 'Sure, here is my decision:\n{"tool": "answer", "arguments": {"query": "q"}}\nthanks'
        self.assertEqual(agent_mod.parse_decision(text), ("tool", ("answer", {"query": "q"})))

    def test_plain_prose_is_a_final_answer(self):
        self.assertEqual(agent_mod.parse_decision("  The bar is open.  "), ("final", "The bar is open."))

    def test_empty_returns_none(self):
        self.assertIsNone(agent_mod.parse_decision("   \n "))


class AgentLoopTests(unittest.TestCase):
    def test_tool_then_final(self):
        seen = []
        calls = scripted(
            [
                '{"tool": "classify_route", "arguments": {"query": "write a python script to sort files"}}',
                '```json\n{"final": "Code query, routed to opencode-free at $0.00."}\n```',
            ],
            seen,
        )
        router = FakeRouter()
        res = agent_mod.run_agent("write a python script to sort files", router=router, lane_call=calls)
        self.assertEqual(res.reply, "Code query, routed to opencode-free at $0.00.")
        self.assertEqual(res.backend, "agent:pollinations")
        self.assertEqual(res.model, "agent:pollinations")
        self.assertEqual((res.cost_usd, res.markup_usd, res.total_usd), (0.0, 0.0, 0.0))
        self.assertTrue(res.meta["agent"])
        self.assertEqual(res.meta["agent_steps"], 2)
        self.assertEqual(res.meta["agent_tools"], ["classify_route"])
        self.assertEqual(res.meta["agent_lane"], "pollinations")
        self.assertIn("Barkeeper agent", res.routing_notes)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["lane"], "pollinations")
        self.assertEqual(seen[0]["system"], load_mission_prompt())
        self.assertIn("write a python script to sort files", seen[0]["user"])
        self.assertIn("classify_route", seen[0]["user"])
        # step 2 carries the real tool result, untruncated
        self.assertIn("Tool classify_route", seen[1]["user"])
        self.assertIn("classified_type", seen[1]["user"])
        self.assertIn("code", seen[1]["user"])
        self.assertEqual(router.calls, [])
        as_dict = res.to_dict()
        self.assertEqual(as_dict["reply"], res.reply)
        self.assertEqual(as_dict["backend"], "agent:pollinations")

    def test_first_lane_fails_second_free_lane_serves(self):
        lanes_seen = []

        def lane_call(lane, system, user):
            lanes_seen.append(lane)
            if lane == "pollinations":
                raise BackendError("pollinations down")
            return '{"final": "answered by the second free lane"}'

        res = agent_mod.run_agent("hi", router=FakeRouter(), lane_call=lane_call)
        self.assertEqual(res.reply, "answered by the second free lane")
        self.assertEqual(res.backend, "agent:opencode-free")
        self.assertEqual(lanes_seen, ["pollinations", "opencode-free"])

    def test_all_lanes_fail_falls_back_to_classic(self):
        lanes_seen = []

        def failing(lane, system, user):
            lanes_seen.append(lane)
            raise BackendError("offline")

        router = FakeRouter()
        res = agent_mod.run_agent("what is the office?", router=router, lane_call=failing)
        self.assertEqual(res.reply, "classic reply")
        self.assertEqual(router.calls, ["what is the office?"])
        self.assertTrue(res.meta["agent_fallback"])
        self.assertIn("free lanes failed", res.meta["agent_fallback_reason"])
        self.assertTrue(res.routing_notes.startswith("Barkeeper agent fallback"))
        self.assertEqual(lanes_seen, ["pollinations", "opencode-free"])
        self.assertNotIn("local", lanes_seen)

    def test_empty_lane_replies_fall_back(self):
        router = FakeRouter()
        calls = scripted(["   ", ""])
        res = agent_mod.run_agent("hi", router=router, lane_call=calls)
        self.assertEqual(res.reply, "classic reply")
        self.assertTrue(res.meta["agent_fallback"])

    def test_step_limit_falls_back(self):
        seen = []
        calls = scripted(['{"tool": "classify_route", "arguments": {"query": "x"}}'] * 5, seen)
        router = FakeRouter()
        res = agent_mod.run_agent("x", router=router, lane_call=calls, max_steps=2)
        self.assertEqual(len(seen), 2)
        self.assertEqual(res.reply, "classic reply")
        self.assertTrue(res.meta["agent_fallback"])
        self.assertIn("step limit (2)", res.meta["agent_fallback_reason"])

    def test_tool_errors_are_fed_back_to_the_model(self):
        seen = []
        calls = scripted(
            [
                '{"tool": "no_such_tool", "arguments": {}}',
                '{"tool": "answer", "arguments": {}}',
                '{"final": "recovered"}',
            ],
            seen,
        )
        res = agent_mod.run_agent("hello", router=FakeRouter(), lane_call=calls)
        self.assertEqual(res.reply, "recovered")
        self.assertEqual(res.meta["agent_steps"], 3)
        self.assertIn("unknown tool: no_such_tool", seen[1]["user"])
        self.assertIn("missing required argument: query", seen[2]["user"])
        self.assertEqual(res.meta["agent_tools"], ["no_such_tool", "answer"])

    def test_plain_prose_reply_is_the_final_answer(self):
        res = agent_mod.run_agent(
            "hello", router=FakeRouter(), lane_call=scripted(["The bar is open. Free lanes only."])
        )
        self.assertEqual(res.reply, "The bar is open. Free lanes only.")
        self.assertEqual(res.meta["agent_tools"], [])
        self.assertEqual(res.meta["agent_steps"], 1)

    def test_no_free_lane_configured_falls_back(self):
        router = FakeRouter()
        res = agent_mod.run_agent("hi", router=router, lanes=[], lane_call=scripted([]))
        self.assertEqual(res.reply, "classic reply")
        self.assertIn("no free lane configured", res.meta["agent_fallback_reason"])


class AnswerQueryDispatchTests(unittest.TestCase):
    def test_classic_default_uses_router_answer(self):
        router = FakeRouter()
        res = agent_mod.answer_query("hi", router=router, env={})
        self.assertEqual(res.reply, "classic reply")
        self.assertEqual(router.calls, ["hi"])
        self.assertNotIn("agent", res.meta)

    def test_agent_mode_runs_agent(self):
        router = FakeRouter()
        res = agent_mod.answer_query(
            "hi",
            router=router,
            env={"ESTACION_BARKEEPER": "agent"},
            lane_call=scripted(['{"final": "agent answer"}']),
        )
        self.assertEqual(res.reply, "agent answer")
        self.assertTrue(res.meta["agent"])
        self.assertEqual(router.calls, [])

    def test_agent_mode_failure_falls_back_to_classic(self):
        router = FakeRouter()
        res = agent_mod.answer_query(
            "hi",
            router=router,
            env={"ESTACION_BARKEEPER": "agent"},
            lane_call=scripted([BackendError("down")]),
        )
        self.assertEqual(res.reply, "classic reply")
        self.assertTrue(res.meta["agent_fallback"])
        self.assertEqual(router.calls, ["hi"])

    def test_agent_mode_unexpected_error_falls_back_to_classic(self):
        router = FakeRouter()
        with mock.patch.object(agent_mod, "run_agent", side_effect=RuntimeError("boom")):
            res = agent_mod.answer_query("hi", router=router, env={"ESTACION_BARKEEPER": "agent"})
        self.assertEqual(res.reply, "classic reply")
        self.assertIn("agent error: boom", res.meta["agent_fallback_reason"])
        self.assertEqual(router.calls, ["hi"])


class ServerWiringTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(srv, "_DATA_DIR", self.dir),
            mock.patch.object(srv, "_DB_FILE", self.dir / "estacion.db"),
            mock.patch.object(analytics, "_DATA_DIR", self.dir),
            mock.patch.object(analytics, "_DB_FILE", self.dir / "estacion.db"),
        ]
        for patch in self._patches:
            patch.start()
        self.server = srv.run_server(0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()

    def _post_answer(self, query):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/answer",
            data=json.dumps({"query": query}).encode(),
            headers={"Content-Type": "application/json", "X-Query-Source": "self"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())

    def test_post_answer_classic_default_unchanged(self):
        with (
            mock.patch.dict(os.environ, {"ESTACION_BARKEEPER": "classic"}),
            mock.patch("estacion.router.chat_completion", return_value="classic canned reply"),
            mock.patch("estacion.router.log_feedback"),
        ):
            data = self._post_answer("what is the office?")
        self.assertEqual(data["reply"], "classic canned reply")
        self.assertEqual(data["backend"], "pollinations")
        self.assertNotIn("agent", data["routing_notes"])

    def test_post_answer_agent_mode(self):
        with (
            mock.patch.dict(os.environ, {"ESTACION_BARKEEPER": "agent"}),
            mock.patch.object(
                agent_mod,
                "_default_lane_call",
                side_effect=lambda lane, system, user: '{"final": "agent-mode reply"}',
            ),
        ):
            data = self._post_answer("hello barkeeper")
        self.assertEqual(data["reply"], "agent-mode reply")
        self.assertEqual(data["backend"], "agent:pollinations")
        self.assertTrue(data["routing_notes"].startswith("Barkeeper agent"))

    def test_post_answer_agent_mode_falls_back_on_lane_failure(self):
        def failing(lane, system, user):
            raise BackendError("lane offline")

        with (
            mock.patch.dict(os.environ, {"ESTACION_BARKEEPER": "agent"}),
            mock.patch.object(agent_mod, "_default_lane_call", side_effect=failing),
            mock.patch("estacion.router.chat_completion", return_value="classic canned reply"),
            mock.patch("estacion.router.log_feedback"),
        ):
            data = self._post_answer("hello barkeeper")
        self.assertEqual(data["reply"], "classic canned reply")
        self.assertTrue(data["routing_notes"].startswith("Barkeeper agent fallback"))


if __name__ == "__main__":
    unittest.main()

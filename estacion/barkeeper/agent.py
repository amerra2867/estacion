"""Free-lane barkeeper agent for Estacion.

Same bar, same contracts; this module adds an optional tool-using barkeeper
that runs on the free lanes only (pollinations, opencode-free — never a paid
lane, never spend). It is selected with ``ESTACION_BARKEEPER=agent``; the
classic classifier + router remains the default and the fallback on any error.

Protocol (the free text lanes have no native tool-calling API):
  1. Each step sends the mission system prompt (``estacion/barkeeper/prompt.md``)
     plus the bar tool schemas and the transcript so far.
  2. The model replies with one JSON object: ``{"tool": name, "arguments": {}}``
     or ``{"final": "answer text"}``.
  3. Tool calls go through ``mcp_bar.call_tool(name, args)``; the loop is
     bounded by ``MAX_STEPS`` (4). On lane, parse or step-limit failure the
     classic router answers instead and the result says so in routing_notes
     and meta (``agent_fallback`` / ``agent_fallback_reason``).
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from typing import Any

from estacion import mcp_bar
from estacion.backends import COST_PER_1K, BackendError, chat_completion
from estacion.barkeeper.prompt import load_mission_prompt
from estacion.router import EstacionRouter, RouterResult

logger = logging.getLogger(__name__)

MAX_STEPS = 4
AGENT_MAX_TOKENS = 800
# Free lanes only, in preference order. The offline "local" lane is not a model
# and is owned by the classic fallback path, so the agent never calls it.
_FREE_AGENT_LANES = ("pollinations", "opencode-free")

LaneCall = Callable[[str, str, str], str]


def barkeeper_mode(env: Mapping[str, str] | None = None) -> str:
    """``ESTACION_BARKEEPER=classic|agent`` — anything but ``agent`` is classic."""
    source = os.environ if env is None else env
    raw = source.get("ESTACION_BARKEEPER", "classic")
    return "agent" if str(raw).strip().lower() == "agent" else "classic"


def free_lanes() -> list[str]:
    """Lanes the agent may call: free ($0.00) text lanes, never a paid lane."""
    return [lane for lane in _FREE_AGENT_LANES if COST_PER_1K.get(lane) == 0.0]


def _default_lane_call(lane: str, system: str, user: str) -> str:
    return chat_completion(lane, lane, user, max_tokens=AGENT_MAX_TOKENS, system=system)


def _ask_lanes(
    lanes: list[str], system: str, user: str, lane_call: LaneCall
) -> tuple[str, str]:
    """Call free lanes in order until one returns a non-empty reply."""
    errors: list[str] = []
    for lane in lanes:
        try:
            reply = lane_call(lane, system, user)
        except Exception as exc:
            errors.append(f"{lane}: {exc}")
            continue
        if isinstance(reply, str) and reply.strip():
            return lane, reply
        errors.append(f"{lane}: empty reply")
    raise BackendError("no free lane answered (" + "; ".join(errors) + ")")


def _first_json_object(text: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    idx = 0
    while True:
        start = text.find("{", idx)
        if start == -1:
            return None
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            idx = start + 1
            continue
        if isinstance(obj, dict):
            return obj
        idx = end


def parse_decision(text: str) -> tuple[str, Any] | None:
    """Parse one model reply into ("tool", (name, args)) or ("final", text).

    Accepts a bare JSON object, a fenced JSON block or JSON embedded in prose;
    a reply with no JSON object is treated as the final answer text.
    """
    raw = text.strip()
    if not raw:
        return None
    candidate = raw
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```"):
            lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            candidate = "\n".join(lines).strip()
    obj: dict[str, Any] | None = None
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            obj = parsed
    except Exception:
        obj = _first_json_object(raw)
    if isinstance(obj, dict):
        tool = obj.get("tool")
        if isinstance(tool, str) and tool.strip():
            args = obj.get("arguments", {})
            if args is None:
                args = {}
            return ("tool", (tool.strip(), args))
        for key in ("final", "answer"):
            value = obj.get(key)
            if isinstance(value, str):
                return ("final", value)
    return ("final", raw)


def build_step_prompt(
    query: str,
    tool_specs: list[dict[str, Any]],
    transcript: list[str],
    step: int,
    max_steps: int,
) -> str:
    """The per-step user message: visitor query + tool schemas + transcript."""
    lines = [
        f"Visitor query:\n{query}",
        "",
        f"Bar tools available now (JSON Schema), step {step} of {max_steps}:\n"
        + json.dumps(tool_specs, ensure_ascii=False),
    ]
    if transcript:
        lines += ["", "Steps so far:"] + transcript
    lines += [
        "",
        'Reply with ONE JSON object only: {"tool": "<name>", "arguments": {...}} '
        'to call a tool, or {"final": "<answer text>"} to answer the visitor.',
    ]
    return "\n".join(lines)


def _error_tool_result(message: str) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps({"error": message}, ensure_ascii=False)}],
        "isError": True,
    }


def _tool_result_text(name: str, args: Any, result: dict[str, Any]) -> str:
    parts: list[str] = []
    content = result.get("content") if isinstance(result, dict) else None
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
    text = "\n".join(parts)
    prefix = "ERROR: " if isinstance(result, dict) and result.get("isError") else ""
    return f"Tool {name}({json.dumps(args, ensure_ascii=False)}) -> {prefix}{text}"


def _agent_result(
    query: str,
    router: EstacionRouter,
    reply: str,
    lane: str,
    tools_used: list[str],
    steps: int,
) -> RouterResult:
    qtype, _ = router.classifier.classify_with_score(query)
    tool_note = ", ".join(tools_used) if tools_used else "none"
    return RouterResult(
        query=query,
        query_type=qtype,
        reply=reply,
        backend=f"agent:{lane}",
        model=f"agent:{lane}",
        cost_usd=0.0,
        markup_usd=0.0,
        total_usd=0.0,
        routing_notes=(
            f"Barkeeper agent: {steps} step(s) via free lane {lane}; tools: {tool_note}."
        ),
        meta={
            "agent": True,
            "agent_steps": steps,
            "agent_tools": list(tools_used),
            "agent_lane": lane,
        },
    )


def _classic_fallback(query: str, router: EstacionRouter, reason: str) -> RouterResult:
    result = router.answer(query)
    result.routing_notes = f"Barkeeper agent fallback ({reason}); " + result.routing_notes
    meta = dict(result.meta or {})
    meta["agent_fallback"] = True
    meta["agent_fallback_reason"] = reason
    result.meta = meta
    return result


def run_agent(
    query: str,
    *,
    router: EstacionRouter | None = None,
    max_steps: int = MAX_STEPS,
    lane_call: LaneCall | None = None,
    lanes: list[str] | None = None,
) -> RouterResult:
    """Run the free-lane barkeeper with bar tools; classic fallback on failure."""
    router = router or EstacionRouter()
    lane_call = lane_call or _default_lane_call
    lane_names = list(lanes) if lanes is not None else free_lanes()
    if not lane_names:
        return _classic_fallback(query, router, "no free lane configured")
    steps_allowed = max(1, int(max_steps))
    mission = load_mission_prompt()
    tool_specs = mcp_bar.list_tools()
    transcript: list[str] = []
    tools_used: list[str] = []

    for step in range(1, steps_allowed + 1):
        user = build_step_prompt(query, tool_specs, transcript, step, steps_allowed)
        try:
            lane, raw = _ask_lanes(lane_names, mission, user, lane_call)
        except Exception as exc:
            logger.warning("barkeeper agent lane failure; classic fallback: %s", exc)
            return _classic_fallback(query, router, f"free lanes failed ({exc})")
        decision = parse_decision(raw)
        if decision is None:
            return _classic_fallback(query, router, "empty model reply")
        kind, payload = decision
        if kind == "final":
            answer_text = str(payload).strip()
            if not answer_text:
                return _classic_fallback(query, router, "empty final answer")
            return _agent_result(query, router, answer_text, lane, tools_used, step)
        name, args = payload
        tools_used.append(name)
        try:
            tool_result = mcp_bar.call_tool(name, args)
        except mcp_bar.UnknownToolError:
            tool_result = _error_tool_result(f"unknown tool: {name}")
        except mcp_bar.InvalidArgumentsError as exc:
            tool_result = _error_tool_result(f"invalid arguments: {exc}")
        transcript.append(_tool_result_text(name, args, tool_result))
    return _classic_fallback(query, router, f"step limit ({steps_allowed}) reached")


def answer_query(
    query: str,
    router: EstacionRouter | None = None,
    *,
    env: Mapping[str, str] | None = None,
    lane_call: LaneCall | None = None,
    max_steps: int = MAX_STEPS,
) -> RouterResult:
    """Answer one visitor query under the configured barkeeper mode.

    classic (default) -> ``router.answer`` (unchanged behaviour).
    agent -> free-lane tool-using barkeeper; any failure falls back to classic.
    """
    router = router or EstacionRouter()
    if barkeeper_mode(env) != "agent":
        return router.answer(query)
    try:
        return run_agent(query, router=router, max_steps=max_steps, lane_call=lane_call)
    except Exception as exc:
        logger.exception("barkeeper agent failed; classic fallback")
        return _classic_fallback(query, router, f"agent error: {exc}")

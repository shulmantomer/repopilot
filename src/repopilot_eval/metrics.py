"""A run's metrics, from its stream-json transcript (PROTOCOL section 7; amendment v2, ADR-017).

- **Requests:** an API request is one assistant message id. Its content blocks arrive as
  several events with the same usage, so each id counts once. Subagents' requests count too.
- **Tokens:** that usage is a snapshot from when the message started. The input side is final
  then, but the output count isn't. Eval runs pass ``--include-partial-messages``, so the
  main session's last ``message_delta`` gives each request's final output count. Subagents'
  requests keep their snapshot and are counted as inexact.
- **Cost:** computed per request from the API's own usage, at the list prices read on
  ``PRICES_READ_ON`` (ADR-016). Claude Code's estimate and token totals are kept, never used.
- **The first edit** is the first Edit, Write or NotebookEdit call that succeeded.
- **End states:** ``completed``, ``max_turns``, ``wall_clock``, ``infra`` (an infrastructure
  error, which gets one rerun) or ``error`` (the agent's session failed on its own).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from repopilot_eval.claude_cli import ToolCall, parse_stream
from repopilot_eval.runpaths import relative_in

PRICES_READ_ON = "2026-10-10"


@dataclass(frozen=True)
class Price:
    """USD per million tokens."""

    input: float
    write_5m: float
    write_1h: float
    read: float
    output: float


# (the highest prompt length a tier covers, or None for no limit; its prices)
PRICES: dict[str, tuple[tuple[int | None, Price], ...]] = {
    "claude-haiku-5-5": (
        (100_000, Price(0.10, 0.125, 0.20, 0.01, 0.50)),
        (None, Price(0.50, 0.625, 1.00, 0.05, 2.50)),
    ),
    "claude-sonnet-5-5": ((None, Price(2.00, 2.50, 4.00, 0.10, 10.00)),),
    "claude-opus-5-5": ((None, Price(4.00, 5.00, 8.00, 0.20, 20.00)),),
}
GEO_MULTIPLIER = {None: 1.0, "global": 1.0, "us": 1.1}  # US-only inference costs 1.1x
MODEL_USAGE_FIELDS = {
    "inputTokens": "input",
    "outputTokens": "output",
    "cacheReadInputTokens": "cache_read",
    "cacheCreationInputTokens": "cache_write",
}
EDIT_TOOLS = ("Edit", "Write", "NotebookEdit", "MultiEdit")
KIT_SERVER = "repo-knowledge"
INFRA_TEXT = re.compile(
    r"usage limit|rate limit|limit reached|overloaded|invalid api key|/login|oauth token|"
    r"authentication|unauthorized|credit balance",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Request:
    message_id: str
    model: str
    subagent: bool
    input: int
    output: int
    cache_read: int
    cache_write_5m: int
    cache_write_1h: int
    service_tier: str | None
    speed: str | None
    inference_geo: str | None
    exact_output: bool = False  # True when a message_delta gave the final output count

    @property
    def prompt(self) -> int:
        """The prompt's length for pricing: every input token, cache reads and writes too."""
        return self.input + self.cache_read + self.cache_write_5m + self.cache_write_1h


def _snapshot(message: dict, subagent: bool) -> dict:
    """A request as its message starts: the input side is final, the output count isn't."""
    use = message.get("usage") or {}
    split = use.get("cache_creation") or {}
    write_5m = split.get("ephemeral_5m_input_tokens")
    write_1h = split.get("ephemeral_1h_input_tokens")
    if write_5m is None and write_1h is None:  # no split: priced as 5-minute writes
        write_5m, write_1h = use.get("cache_creation_input_tokens") or 0, 0
    return {
        "message_id": message["id"],
        "model": str(message.get("model") or ""),
        "subagent": subagent,
        "input": use.get("input_tokens") or 0,
        "output": use.get("output_tokens") or 0,
        "cache_read": use.get("cache_read_input_tokens") or 0,
        "cache_write_5m": write_5m or 0,
        "cache_write_1h": write_1h or 0,
        "service_tier": use.get("service_tier"),
        "speed": use.get("speed"),
        "inference_geo": use.get("inference_geo"),
    }


def requests(events: Sequence[dict]) -> list[Request]:
    """One entry per API request, in order.

    ``assistant`` events carry the usage of when their message started, so their output counts
    are partial. With ``--include-partial-messages``, the main session's ``message_delta``
    events carry the cumulative output count, and the last one is final. Subagents' requests
    get no stream events and keep their partial counts.
    """
    found: dict[str, dict] = {}
    current = None  # the main session's message being streamed
    for event in events:
        kind = event.get("type")
        if kind == "stream_event":
            raw = event.get("event") or {}
            if raw.get("type") == "message_start":
                message = raw.get("message") or {}
                current = message.get("id")
                if current and current not in found:
                    found[current] = _snapshot(message, subagent=False)
            elif raw.get("type") == "message_delta" and current in found:
                output = (raw.get("usage") or {}).get("output_tokens")
                if output is not None:
                    found[current]["output"] = output
                    found[current]["exact_output"] = True
        elif kind == "assistant":
            message = event.get("message") or {}
            message_id = message.get("id")
            if message_id and message_id not in found:
                found[message_id] = _snapshot(message, event.get("parent_tool_use_id") is not None)
    return [Request(**fields) for fields in found.values()]


def request_cost(request: Request) -> float | None:
    """The request's list price in USD, or None when no verified price covers it."""
    tiers = PRICES.get(request.model)
    geo = GEO_MULTIPLIER.get(request.inference_geo)
    standard = request.service_tier in (None, "standard") and request.speed in (None, "standard")
    if tiers is None or geo is None or not standard:
        return None
    price = next(p for limit, p in tiers if limit is None or request.prompt <= limit)
    tokens = (
        request.input * price.input
        + request.cache_write_5m * price.write_5m
        + request.cache_write_1h * price.write_1h
        + request.cache_read * price.read
        + request.output * price.output
    )
    return geo * tokens / 1_000_000


def end_state(
    result: dict | None, *, timed_out: bool, tool_calls: int, stderr: str = ""
) -> tuple[str, str | None]:
    if timed_out:
        return "wall_clock", None
    if result is not None:
        status = result.get("api_error_status")
        if status is not None:
            return "infra", f"API error {status}"
        text = f"{result.get('result') or ''}\n{stderr}"
        match = INFRA_TEXT.search(text)
        if result.get("is_error") and match:
            return "infra", match.group(0)
        subtype = str(result.get("subtype") or "")
        if subtype == "error_max_turns":
            return "max_turns", None
        if subtype == "success" and not result.get("is_error"):
            return "completed", None
        return "error", subtype or "error"
    match = INFRA_TEXT.search(stderr)
    if match:
        return "infra", match.group(0)
    if tool_calls == 0:
        return "infra", "ended before the first tool call, with no result"
    return "error", "ended without a result event"


def _file_of(call: ToolCall) -> str | None:
    raw = call.input.get("file_path") or call.input.get("notebook_path")
    return str(raw) if raw else None


def first_edit(calls: Sequence[ToolCall], ws: Path, source_files: Sequence[str]) -> dict:
    """Distinct files read before the first successful edit, and where that edit landed."""
    read: set[str] = set()
    for call in calls:
        ok = not call.is_error and not call.denied
        raw = _file_of(call)
        if call.name in EDIT_TOOLS and ok and raw:
            target = relative_in(ws, raw)
            return {
                "files_read_before_first_edit": len(read),
                "first_edit": target,
                "first_edit_in_fix_files": None if target is None else target in source_files,
            }
        if call.name == "Read" and ok and raw:
            read.add(relative_in(ws, raw) or str(raw))
    return {
        "files_read_before_first_edit": len(read),
        "first_edit": None,
        "first_edit_in_fix_files": None,
    }


def kit_usage(calls: Sequence[ToolCall], hook_events: Sequence[dict]) -> dict:
    prefix = f"mcp__{KIT_SERVER}__"
    contexts = [
        str(event.get("stdout") or "")
        for event in hook_events
        if event.get("subtype") == "hook_response" and event.get("hook_event") == "SessionStart"
    ]
    return {
        "mcp_calls": dict(
            Counter(c.name[len(prefix) :] for c in calls if c.name.startswith(prefix))
        ),
        "skills": dict(Counter(str(c.input.get("skill")) for c in calls if c.name == "Skill")),
        "reviewer_calls": sum(
            1
            for c in calls
            if c.name in ("Agent", "Task") and "reviewer" in str(c.input.get("subagent_type", ""))
        ),
        "session_context": any("repopilot:fix-issue" in text for text in contexts),
    }


def parse_events(lines: Sequence[str]) -> list[dict]:
    events = []
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def run_metrics(
    lines: Sequence[str],
    *,
    ws: Path,
    source_files: Sequence[str],
    timed_out: bool,
    exit_code: int | None,
    duration_s: float,
    stderr: str = "",
) -> dict:
    events = parse_events(lines)
    transcript = parse_stream(lines)
    found = requests(events)
    costs = [request_cost(request) for request in found]
    result = transcript.result
    state, reason = end_state(
        result, timed_out=timed_out, tool_calls=len(transcript.calls), stderr=stderr
    )
    model_usage = (result or {}).get("modelUsage") or {}
    return {
        "end_state": state,
        "end_reason": reason,
        "exit_code": exit_code,
        "turns": (result or {}).get("num_turns"),
        "api_requests": len(found),
        "subagent_requests": sum(1 for request in found if request.subagent),
        "models": sorted({request.model for request in found}),
        "tokens": {
            "input": sum(r.input for r in found),
            "output": sum(r.output for r in found),
            "cache_read": sum(r.cache_read for r in found),
            "cache_write_5m": sum(r.cache_write_5m for r in found),
            "cache_write_1h": sum(r.cache_write_1h for r in found),
        },
        "inexact_output_requests": sum(1 for request in found if not request.exact_output),
        "cost_usd": None if None in costs else round(sum(costs), 6),
        "unpriced_requests": sum(1 for cost in costs if cost is None),
        "prices_read_on": PRICES_READ_ON,
        "claude_code_estimate_usd": (result or {}).get("total_cost_usd"),
        "claude_code_cost_basis": {
            model: (entry or {}).get("costBasis") for model, entry in model_usage.items()
        },
        "claude_code_tokens": {  # Claude Code's own totals, to cross-check ours
            model: {
                ours: (entry or {})[theirs]
                for theirs, ours in MODEL_USAGE_FIELDS.items()
                if theirs in (entry or {})
            }
            for model, entry in model_usage.items()
        },
        "wall_time_s": round(duration_s, 1),
        "tool_calls": dict(Counter(call.name for call in transcript.calls)),
        **first_edit(transcript.calls, ws, source_files),
        "kit": kit_usage(transcript.calls, transcript.hook_events),
    }

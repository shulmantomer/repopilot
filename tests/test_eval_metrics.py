"""Run metrics from stream-json transcripts: tokens and cost per request, first edit, end state."""

import json
from pathlib import Path

import pytest

from repopilot_eval.metrics import Request, end_state, request_cost, run_metrics

HAIKU = "claude-haiku-5-5"


def usage(inp=0, out=0, read=0, write_5m=0, write_1h=0, **extra):
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write_5m + write_1h,
        "cache_creation": {
            "ephemeral_5m_input_tokens": write_5m,
            "ephemeral_1h_input_tokens": write_1h,
        },
        "service_tier": "standard",
        "inference_geo": "global",
        **extra,
    }


def assistant(message_id, blocks, use, *, parent=None, model=HAIKU):
    message = {"id": message_id, "model": model, "content": blocks, "usage": use}
    return {"type": "assistant", "message": message, "parent_tool_use_id": parent}


def tool_use(call_id, name, **arguments):
    return {"type": "tool_use", "id": call_id, "name": name, "input": arguments}


def tool_result(call_id, text="ok", is_error=False):
    block = {"type": "tool_result", "tool_use_id": call_id, "content": text, "is_error": is_error}
    return {"type": "user", "message": {"content": [block]}}


def result(subtype="success", **extra):
    return {"type": "result", "subtype": subtype, "is_error": False, "num_turns": 3, **extra}


def lines(*events):
    return [json.dumps(event) for event in events]


def metrics(events, tmp_path, **kwargs):
    defaults = {
        "ws": tmp_path,
        "source_files": ["pkg/core.py"],
        "timed_out": False,
        "exit_code": 0,
        "duration_s": 12.34,
    }
    return run_metrics(lines(*events), **{**defaults, **kwargs})


def test_an_api_message_split_over_several_events_counts_once(tmp_path):
    use = usage(inp=10, out=20, read=1000, write_1h=500)
    events = [
        assistant("m1", [{"type": "thinking", "thinking": "..."}], use),
        assistant("m1", [tool_use("t1", "Read", file_path="pkg/core.py")], use),
        tool_result("t1"),
        assistant("m2", [{"type": "text", "text": "done"}], usage(inp=5, out=7, read=1500)),
        result(),
    ]

    m = metrics(events, tmp_path)

    assert m["api_requests"] == 2 and m["turns"] == 3
    assert m["tokens"] == {
        "input": 15,
        "output": 27,
        "cache_read": 2500,
        "cache_write_5m": 0,
        "cache_write_1h": 500,
    }


def stream_event(raw):
    return {"type": "stream_event", "event": raw, "parent_tool_use_id": None}


def test_final_output_tokens_come_from_message_delta_when_partial_messages_are_on(tmp_path):
    start = usage(inp=10, out=2, read=1000, write_1h=500)
    events = [
        stream_event({"type": "message_start", "message": {"id": "m1", "usage": start}}),
        assistant("m1", [tool_use("t1", "Read", file_path="a.py")], start),  # a start snapshot
        stream_event({"type": "message_delta", "usage": {"output_tokens": 40}}),
        stream_event({"type": "message_delta", "usage": {"output_tokens": 120}}),  # cumulative
        stream_event({"type": "message_stop"}),
        tool_result("t1"),
        assistant("s1", [], usage(inp=7, out=3), parent="t1"),  # a subagent: no stream events
        result(modelUsage={HAIKU: {"outputTokens": 400, "inputTokens": 17}}),
    ]

    m = metrics(events, tmp_path)

    assert m["tokens"]["output"] == 123  # 120 final + 3 from the subagent's start snapshot
    assert m["inexact_output_requests"] == 1
    assert m["claude_code_tokens"] == {HAIKU: {"input": 17, "output": 400}}


def test_without_partial_messages_every_request_is_inexact(tmp_path):
    events = [assistant("m1", [], usage(out=5)), assistant("m2", [], usage(out=6)), result()]

    assert metrics(events, tmp_path)["inexact_output_requests"] == 2


def test_haiku_requests_are_priced_by_their_own_prompt_length():
    short = Request("a", HAIKU, False, 100, 1000, 99_000, 900, 0, "standard", None, "global")
    long = Request("b", HAIKU, False, 100, 1000, 99_000, 0, 901, "standard", None, "global")

    assert short.prompt == 100_000 and long.prompt == 100_001
    # 100 x $0.10 + 900 x $0.125 + 99,000 x $0.01 + 1,000 x $0.50, per million tokens
    assert request_cost(short) == pytest.approx((10 + 112.5 + 990 + 500) / 1e6)
    # over 100K: 100 x $0.50 + 901 x $1 (1-hour writes) + 99,000 x $0.05 + 1,000 x $2.50
    assert request_cost(long) == pytest.approx((50 + 901 + 4950 + 2500) / 1e6)


def test_sonnet_has_one_tier_and_an_unknown_model_or_tier_is_unpriced():
    sonnet = Request("s", "claude-sonnet-5-5", False, 1000, 100, 0, 0, 0, "standard", None, None)
    unknown = Request("u", "claude-other-1", False, 1000, 100, 0, 0, 0, "standard", None, None)
    priority = Request("p", HAIKU, False, 1000, 100, 0, 0, 0, "priority", None, None)

    assert request_cost(sonnet) == pytest.approx((2000 + 1000) / 1e6)
    assert request_cost(unknown) is None and request_cost(priority) is None


def test_cost_sums_every_request_and_is_none_when_one_is_unpriced(tmp_path):
    priced = [
        assistant("m1", [], usage(inp=50_000)),
        assistant("m2", [], usage(out=1000)),
        result(),
    ]
    mixed = [assistant("m1", [], usage(inp=50_000)), assistant("m2", [], usage(), model="x")]

    # 50,000 x $0.10 + 1,000 x $0.50, per million tokens
    assert metrics(priced, tmp_path)["cost_usd"] == pytest.approx(0.0055)
    unpriced = metrics(mixed, tmp_path)
    assert unpriced["cost_usd"] is None and unpriced["unpriced_requests"] == 1


def test_subagent_requests_count_and_are_marked(tmp_path):
    events = [
        assistant("m1", [tool_use("t1", "Agent", subagent_type="repopilot:reviewer")], usage()),
        assistant("s1", [tool_use("t2", "Read", file_path="a.py")], usage(), parent="t1"),
        tool_result("t2"),
        tool_result("t1", "review: fine"),
        result(),
    ]

    m = metrics(events, tmp_path)

    assert m["api_requests"] == 2 and m["subagent_requests"] == 1
    assert m["kit"]["reviewer_calls"] == 1


def test_files_read_before_the_first_successful_edit(tmp_path):
    ws = tmp_path / "ws"
    events = [
        assistant("m1", [tool_use("r1", "Read", file_path=str(ws / "pkg" / "a.py"))], usage()),
        tool_result("r1"),
        assistant("m2", [tool_use("r2", "Read", file_path="pkg/core.py")], usage()),
        tool_result("r2"),
        assistant("m3", [tool_use("r3", "Read", file_path=str(ws / "pkg" / "a.py"))], usage()),
        tool_result("r3"),
        assistant("m4", [tool_use("e1", "Edit", file_path="pkg/missing.py")], usage()),
        tool_result("e1", "File does not exist", is_error=True),
        assistant("m5", [tool_use("e2", "Edit", file_path=str(ws / "pkg" / "core.py"))], usage()),
        tool_result("e2"),
        assistant("m6", [tool_use("r4", "Read", file_path="pkg/late.py")], usage()),
        tool_result("r4"),
        result(),
    ]

    m = metrics(events, tmp_path, ws=ws)

    assert m["files_read_before_first_edit"] == 2  # a.py twice, core.py once
    assert m["first_edit"] == "pkg/core.py" and m["first_edit_in_fix_files"] is True


def test_a_run_without_edits_has_no_first_edit(tmp_path):
    m = metrics([assistant("m1", [], usage()), result()], tmp_path)

    assert m["first_edit"] is None and m["first_edit_in_fix_files"] is None


def test_a_killed_run_has_no_result_but_still_counts_its_requests(tmp_path):
    events = [assistant("m1", [tool_use("t1", "Bash", command="pytest")], usage(out=5))]

    m = metrics(events, tmp_path, timed_out=True, exit_code=None)

    assert m["end_state"] == "wall_clock" and m["turns"] is None and m["api_requests"] == 1
    assert m["claude_code_estimate_usd"] is None


@pytest.mark.parametrize(
    "event, timed_out, calls, stderr, expected",
    [
        (result(), False, 3, "", ("completed", None)),
        (result("error_max_turns"), False, 9, "", ("max_turns", None)),
        (None, True, 2, "", ("wall_clock", None)),
        (result(is_error=True, api_error_status=429), False, 1, "", ("infra", "API error 429")),
        (result(is_error=True, result="Claude AI usage limit reached"), False, 0, "", "infra"),
        (None, False, 0, "Error: Invalid API key", "infra"),
        (None, False, 0, "", ("infra", "ended before the first tool call, with no result")),
        (None, False, 4, "", ("error", "ended without a result event")),
        (result("error_during_execution", is_error=True), False, 2, "", "error"),
    ],
)  # fmt: skip
def test_end_states(event, timed_out, calls, stderr, expected):
    state = end_state(event, timed_out=timed_out, tool_calls=calls, stderr=stderr)

    if isinstance(expected, str):
        assert state[0] == expected
    else:
        assert state == expected


def test_kit_usage_counts_tools_skills_and_the_session_context(tmp_path):
    events = [
        {
            "type": "system",
            "subtype": "hook_response",
            "hook_event": "SessionStart",
            "stdout": "... follow the repopilot:fix-issue skill.",
        },
        assistant(
            "m1",
            [
                tool_use("t1", "mcp__repo-knowledge__search", query="x"),
                tool_use("t2", "mcp__repo-knowledge__search", query="y"),
                tool_use("t3", "Skill", skill="repopilot:fix-issue"),
            ],
            usage(),
        ),
        result(),
    ]

    kit = metrics(events, tmp_path)["kit"]

    assert kit["mcp_calls"] == {"search": 2}
    assert kit["skills"] == {"repopilot:fix-issue": 1}
    assert kit["session_context"] is True and kit["reviewer_calls"] == 0


def test_claude_codes_own_estimate_is_kept_but_not_used(tmp_path):
    model_usage = {HAIKU: {"costUSD": 0.29, "costBasis": "unknown"}}
    events = [
        assistant("m1", [], usage(inp=50_000)),
        result(total_cost_usd=0.29, modelUsage=model_usage),
    ]

    m = metrics(events, tmp_path)

    assert m["cost_usd"] == pytest.approx(0.005)
    assert m["claude_code_estimate_usd"] == 0.29
    assert m["claude_code_cost_basis"] == {HAIKU: "unknown"}
    assert m["wall_time_s"] == 12.3 and m["tool_calls"] == {}
    assert Path(m["prices_read_on"]).name == "2026-10-10"

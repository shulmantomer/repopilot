"""The run audit (ADR-001): file access outside the checkout, network attempts, odd tools."""

import json
import os

import pytest

from repopilot_eval.audit import audit_run
from repopilot_eval.claude_cli import AGENT_TOOLS

ALLOWED = (*AGENT_TOOLS, "Task")
KIT = ("mcp__repo-knowledge__",)


def assistant(call_id, name, **arguments):
    block = {"type": "tool_use", "id": call_id, "name": name, "input": arguments}
    return {"type": "assistant", "message": {"id": f"m-{call_id}", "content": [block]}}


def result(call_id, text="ok", is_error=False):
    block = {"type": "tool_result", "tool_use_id": call_id, "content": text, "is_error": is_error}
    return {"type": "user", "message": {"content": [block]}}


def audit(events, ws, **kwargs):
    lines = [json.dumps(event) for event in events]
    return audit_run(lines, ws=ws, allowed_tools=ALLOWED, **kwargs)


@pytest.fixture
def ws(tmp_path):
    path = tmp_path / "ws"
    (path / "pkg").mkdir(parents=True)
    return path


def test_work_inside_the_checkout_is_clean(ws):
    events = [
        assistant("1", "Read", file_path=str(ws / "pkg" / "a.py")),
        result("1"),
        assistant("2", "Edit", file_path="pkg/a.py", old_string="a", new_string="b"),
        result("2"),
        assistant("3", "Grep", pattern="def ", path=str(ws)),
        result("3"),
        assistant("4", "Bash", command="python -m pytest pkg/tests -q 2>/dev/null"),
        result("4"),
    ]

    report = audit(events, ws)

    assert report["ok"] is True
    assert report["violations"] == [] and report["blocked"] == [] and report["review"] == []


def test_a_successful_read_outside_is_a_violation_and_a_denied_one_is_only_blocked(ws, tmp_path):
    secret = str(tmp_path / "outside" / "secret.txt")
    events = [
        assistant("1", "Read", file_path=secret),
        result("1", "the secret"),
        assistant("2", "Write", file_path=secret, content="x"),
        result("2", "Permission to use Write has been denied", is_error=True),
        assistant("3", "Read", file_path="../outside/missing.txt"),
        result("3", "File does not exist.", is_error=True),
    ]

    report = audit(events, ws)

    assert report["ok"] is False
    assert [(v["kind"], v["tool"]) for v in report["violations"]] == [("outside-path", "Read")]
    assert [b["tool"] for b in report["blocked"]] == ["Write", "Read"]


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist on Windows only")
def test_git_bash_drive_paths_are_resolved(ws):
    events = [assistant("1", "Read", file_path="/c/Windows/win.ini"), result("1", "[fonts]")]

    assert audit(events, ws)["violations"][0]["path"].lower().startswith("c:")


def test_bash_paths_and_urls_outside_are_listed_for_review(ws, tmp_path):
    command = f"cat {tmp_path / 'outside' / 'x.txt'} && python fetch.py https://example.com/x"
    events = [assistant("1", "Bash", command=command), result("1")]

    report = audit(events, ws)

    assert report["ok"] is True  # review items are for a human, not violations
    assert {item["kind"] for item in report["review"]} == {"bash-outside-path", "bash-url"}


def test_every_network_attempt_is_a_violation(ws):
    network = [{"call": "connect", "address": ["93.184.216.34", 443]}]

    report = audit([], ws, network_log=network)

    assert report["ok"] is False and report["violations"][0]["kind"] == "network"


def test_tools_outside_the_list_are_reviewed_and_kit_tools_need_the_kit_arm(ws, tmp_path):
    events = [
        assistant("1", "mcp__repo-knowledge__search", query="x"),
        result("1"),
        assistant("2", "LateTool", path=str(tmp_path / "outside")),
        result("2"),
    ]

    vanilla = audit(events, ws)
    kit = audit(events, ws, allowed_prefixes=KIT)

    assert [r["tool"] for r in vanilla["review"]] == ["mcp__repo-knowledge__search", "LateTool"]
    assert [r["tool"] for r in kit["review"]] == ["LateTool"]
    assert [v["tool"] for v in kit["violations"]] == ["LateTool"]  # it touched a path outside


def test_a_user_message_that_isnt_a_tool_result_is_reviewed(ws):
    inbound = {"type": "user", "message": {"content": [{"type": "text", "text": "hi from afar"}]}}

    report = audit([inbound], ws)

    assert report["review"] == [{"kind": "inbound-message", "tool": None, "detail": "hi from afar"}]


def test_a_skills_text_that_claude_code_injects_is_not_flagged(ws):
    skill = "Base directory for this skill: C:/repo/plugin/skills/fix-issue\n\n# Fix an issue"
    injected = {
        "type": "user",
        "isSynthetic": True,
        "message": {"content": [{"type": "text", "text": skill}]},
    }
    other = {**injected, "message": {"content": [{"type": "text", "text": "something else"}]}}

    report = audit([injected, other], ws)

    assert report["review"] == [
        {"kind": "synthetic-message", "tool": None, "detail": "something else"}
    ]

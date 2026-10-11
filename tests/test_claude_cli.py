import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from repopilot_eval.claude_cli import (
    AGENT_TOOLS,
    ALLOW_RULES,
    DENY_RULES,
    HOOK_SCRIPT,
    RunOptions,
    build_command,
    build_settings,
    parse_stream,
    read_jsonl,
    run_claude,
)

CLAUDE = Path("C/claude.exe")
SETTINGS = Path("S/settings.json")


def test_baseline_settings_only_add_the_logging_hooks(tmp_path):
    log = tmp_path / "hooks.jsonl"

    settings = build_settings(recipe=False, hook_python=Path("P/python.exe"), hook_log=log)

    assert set(settings) == {"hooks"}
    assert set(settings["hooks"]) == {"InstructionsLoaded", "SessionStart", "PreToolUse"}
    entry = settings["hooks"]["PreToolUse"][0]
    assert entry["matcher"] == "*"
    assert entry["hooks"] == [
        {
            "type": "command",
            "command": str(Path("P/python.exe")),
            "args": ["-I", str(HOOK_SCRIPT), str(log)],
        }
    ]


def test_recipe_settings_set_the_rules_and_turn_off_connectors(tmp_path):
    settings = build_settings(
        recipe=True, hook_python=Path("P/python.exe"), hook_log=tmp_path / "hooks.jsonl"
    )

    assert settings["permissions"] == {"allow": list(ALLOW_RULES), "deny": list(DENY_RULES)}
    assert settings["disableClaudeAiConnectors"] is True
    assert settings["syncClaudeAiPlugins"] is False
    assert "Edit(./**)" in ALLOW_RULES
    # Write(path) rules are never consulted: Edit rules govern every file-writing tool.
    assert not any(rule.startswith("Write(") for rule in ALLOW_RULES + DENY_RULES)


def test_both_arms_allow_skills_and_the_kits_mcp_server(tmp_path):
    # In dontAsk mode a skill or an MCP tool without an allow rule is denied. The rules go into
    # both arms, so the settings stay identical; in the vanilla arm they match nothing.
    settings = build_settings(
        recipe=True,
        hook_python=Path("P/python.exe"),
        hook_log=tmp_path / "hooks.jsonl",
        mcp_servers=("repo-knowledge",),
    )

    allow = settings["permissions"]["allow"]
    assert "Skill" in allow and "mcp__repo-knowledge" in allow
    assert allow[: len(ALLOW_RULES)] == list(ALLOW_RULES)


def test_the_read_fence_setting_is_opt_in(tmp_path):
    # With it on, commands the shell parser can't trace prompt too, which in dontAsk mode
    # denied python -c "..." in the first smoke session.
    settings = build_settings(
        recipe=True,
        hook_python=Path("P/python.exe"),
        hook_log=tmp_path / "hooks.jsonl",
        block_reads=True,
    )

    assert settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True


def test_baseline_command_adds_only_output_model_and_limits():
    options = RunOptions(model="m", max_turns=20, recipe=False, budget_usd=0.5)

    assert build_command(CLAUDE, SETTINGS, options) == [
        str(CLAUDE),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        "m",
        "--max-turns",
        "20",
        "--settings",
        str(SETTINGS),
        "--max-budget-usd",
        "0.50",
    ]


def test_recipe_commands_differ_only_in_how_user_settings_are_excluded():
    r1 = build_command(CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50))
    r2 = build_command(
        CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50, variant="setting-sources")
    )

    common = [
        str(CLAUDE),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        "m",
        "--max-turns",
        "50",
        "--settings",
        str(SETTINGS),
        "--effort",
        "medium",
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--tools",
        ",".join(AGENT_TOOLS),
    ]
    assert r1 == common + ["--restricted"]
    assert r2 == common + ["--setting-sources", "project,local"]
    assert not {"WebFetch", "WebSearch", "PowerShell"} & set(AGENT_TOOLS)


def test_the_kit_arm_adds_only_the_plugin_and_its_mcp_config():
    vanilla = build_command(CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50))
    kit = build_command(
        CLAUDE,
        SETTINGS,
        RunOptions(model="m", max_turns=50, plugin_dir=Path("K"), mcp_config=Path("K/mcp.json")),
    )

    assert kit == vanilla + [
        "--plugin-dir",
        str(Path("K")),
        "--mcp-config",
        str(Path("K/mcp.json")),
    ]


def test_the_plugins_own_mcp_route_drops_only_the_strict_mcp_flag():
    strict = build_command(
        CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50, plugin_dir=Path("K"))
    )
    loose = build_command(
        CLAUDE,
        SETTINGS,
        RunOptions(model="m", max_turns=50, plugin_dir=Path("K"), strict_mcp=False),
    )

    assert "--strict-mcp-config" in strict and "--strict-mcp-config" not in loose
    assert [arg for arg in strict if arg != "--strict-mcp-config"] == loose


def test_partial_messages_add_one_output_flag_next_to_the_output_format():
    plain = build_command(CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50))
    partial = build_command(
        CLAUDE, SETTINGS, RunOptions(model="m", max_turns=50, partial_messages=True)
    )

    assert partial == plain[:5] + ["--include-partial-messages"] + plain[5:]
    assert plain[3:5] == ["stream-json", "--verbose"]


def test_an_unknown_variant_is_rejected():
    with pytest.raises(ValueError):
        RunOptions(model="m", max_turns=1, variant="bare")


def events_to_lines(events) -> list[str]:
    return [event if isinstance(event, str) else json.dumps(event) for event in events]


def test_parse_stream_joins_tool_calls_with_results_and_denials():
    events = [
        {"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "tools": ["Bash"]},
        {"type": "system", "subtype": "hook_response", "hook_name": "SessionStart"},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Running the checks."},
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pwd"}},
                    {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "x"}},
                ]
            },
            "parent_tool_use_id": None,
        },
        {"type": "system", "subtype": "permission_denied", "tool_use_id": "t2"},
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": [{"type": "text", "text": "/c/ws"}],
                    },
                    {
                        "type": "tool_result",
                        "tool_use_id": "t2",
                        "content": "Permission to use Read has been denied.",
                        "is_error": True,
                    },
                ]
            },
        },
        "this line is not JSON",
        {
            "type": "result",
            "subtype": "success",
            "result": "CANARY=NONE",
            "num_turns": 2,
            "permission_denials": [{"tool_name": "Read", "tool_use_id": "t2"}],
        },
    ]

    transcript = parse_stream(events_to_lines(events))

    assert transcript.init["model"] == "claude-haiku-5-5"
    assert [(c.id, c.name, c.output, c.denied) for c in transcript.calls] == [
        ("t1", "Bash", "/c/ws", False),
        ("t2", "Read", "Permission to use Read has been denied.", True),
    ]
    assert transcript.final_text == "CANARY=NONE"
    assert (transcript.bad_lines, len(transcript.denials), len(transcript.hook_events)) == (1, 2, 1)


def test_a_denial_without_an_id_is_recognised_from_the_tool_result():
    events = [
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]},
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "Permission to use Bash with command pip has been denied.",
                        "is_error": True,
                    }
                ]
            },
        },
    ]

    assert parse_stream(events_to_lines(events)).calls[0].denied is True


FAKE_CLAUDE = """\
import json, sys
prompt = sys.stdin.read()
print(json.dumps({"type": "system", "subtype": "init", "model": "fake"}))
print(json.dumps({"type": "result", "subtype": "success", "result": prompt.upper()}))
print("warning: fake", file=sys.stderr)
"""


def test_run_claude_feeds_the_prompt_on_stdin_and_parses_stdout_only(tmp_path):
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE_CLAUDE, encoding="utf-8")

    run = run_claude(
        [sys.executable, str(fake)],
        cwd=tmp_path,
        env=dict(os.environ),
        prompt="hello\nworld",
        out_dir=tmp_path / "out",
        timeout_s=60,
    )

    assert (run.process.timed_out, run.process.exit_code) == (False, 0)
    assert run.transcript.init["model"] == "fake"
    assert run.transcript.final_text == "HELLO\nWORLD"
    assert "warning: fake" in run.stderr_path.read_text(encoding="utf-8")
    assert (tmp_path / "out" / "prompt.txt").read_bytes() == b"hello\nworld"


def run_hook(stdin: str, log: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(HOOK_SCRIPT), str(log)],
        input=stdin.encode("utf-8"),
        capture_output=True,
        timeout=60,
    )


def test_each_hook_call_appends_its_input_as_one_json_line(tmp_path):
    log = tmp_path / "logs" / "hooks.jsonl"

    for event in ("SessionStart", "PreToolUse"):
        proc = run_hook(json.dumps({"hook_event_name": event, "effort": "medium"}), log)
        # A SessionStart hook's stdout becomes context for Claude, so the logger prints nothing.
        assert (proc.returncode, proc.stdout) == (0, b"")

    entries = read_jsonl(log)
    assert [entry["input"]["hook_event_name"] for entry in entries] == [
        "SessionStart",
        "PreToolUse",
    ]
    assert all(isinstance(entry["logged_at"], float) for entry in entries)


def test_unparseable_hook_input_is_kept_raw_and_never_blocks(tmp_path):
    proc = run_hook("not json", tmp_path / "hooks.jsonl")

    assert (proc.returncode, proc.stdout) == (0, b"")
    assert read_jsonl(tmp_path / "hooks.jsonl")[0]["raw"] == "not json"
    assert read_jsonl(tmp_path / "missing.jsonl") == []

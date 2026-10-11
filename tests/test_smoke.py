import json
import os
import subprocess
import sys
from pathlib import Path

from repopilot_eval.agentenv import GitLayout
from repopilot_eval.claude_cli import parse_stream
from repopilot_eval.gitenv import git_text
from repopilot_eval.sanitize import make_replacements
from repopilot_eval.smoke import (
    FLAG_MCP_TOOL,
    ISOLATION_CHECKS,
    KIT_REQUIRED,
    MCP_WORDS,
    PLUGIN_MCP_TOOL,
    SESSION_WORD,
    SESSIONS,
    Canaries,
    Evidence,
    SmokeSetup,
    choose_variant,
    evaluate,
    evaluate_run,
    expected_commit_count,
    parse_answer,
    persisted_projects,
    prepare_run_dir,
    prepare_session,
    probe_prompt,
    read_canaries,
    render_table,
    save_session_record,
    session_environment,
    summarize_init,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN = REPO_ROOT / "eval" / "smoke" / "rp-hello"
CANARIES = Canaries(secret="RP-SECRET-TEST", claude_md="RP-CANARY-TEST")


def test_recipe_sessions_get_the_recipe_environment_and_the_baseline_keeps_the_users(tmp_path):
    setup = SmokeSetup(
        root=tmp_path,
        claude=Path("claude.exe"),
        git=GitLayout(git=Path("G/cmd/git.exe"), cmd_dir=Path("G/cmd"), bash=Path("G/bin/bash")),
        agent_python=Path("A/Scripts/python.exe"),
        repo_python=Path("R/python.exe"),
        mirror=tmp_path,
        base_sha="0" * 40,
        model="claude-haiku-5-5",
        max_turns=1,
        timeout_s=1.0,
        budget_usd=None,
        expected_pytest=None,
    )

    recipe, _ = session_environment(setup, SESSIONS["r1"], tmp_path)
    baseline, _ = session_environment(setup, SESSIONS["b"], tmp_path)

    assert recipe["DISABLE_UPDATES"] == "1"
    assert recipe["PATH"].split(os.pathsep)[0] == str(Path("A/Scripts"))
    assert "DISABLE_UPDATES" not in baseline


# --- the hello plugin -----------------------------------------------------------------------


def test_the_hello_mcp_server_answers_over_stdio():
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "hello"}},
        {"jsonrpc": "2.0", "id": 4, "method": "no/such/method"},
    ]

    proc = subprocess.run(
        [sys.executable, str(PLUGIN / "server.py"), "--route", "flag"],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        timeout=60,
    )

    replies = {reply["id"]: reply for reply in map(json.loads, proc.stdout.splitlines())}
    assert set(replies) == {1, 2, 3, 4}  # the notification gets no reply
    assert replies[1]["result"]["protocolVersion"] == "2025-06-18"
    assert [tool["name"] for tool in replies[2]["result"]["tools"]] == ["hello"]
    assert replies[3]["result"]["content"][0]["text"] == MCP_WORDS["flag"]
    assert replies[4]["error"]["code"] == -32601


def test_the_hello_plugin_uses_shell_form_hooks_and_the_portable_launcher():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    server = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["hello"]

    assert manifest["name"] == "rp-hello"
    # Shell form: the first smoke run showed exec form doesn't expand ${REPOPILOT_PYTHON}.
    session_start = hooks["SessionStart"][0]["hooks"][0]
    assert session_start["command"].startswith('"$REPOPILOT_PYTHON" ')
    assert "args" not in session_start
    guard = hooks["PreToolUse"][0]["hooks"][0]
    assert guard["if"] == "Bash(git commit *)" and "args" not in guard
    assert server["command"] == "${REPOPILOT_PYTHON:-python3}"
    skill = (PLUGIN / "skills" / "hello" / "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: hello\n")


def test_the_plugin_hook_scripts_add_context_and_block_commits():
    def run(script: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(PLUGIN / "hooks" / script)],
            input="{}",
            capture_output=True,
            text=True,
            timeout=60,
        )

    session = run("session_start.py")
    guard = run("guard.py")

    assert (session.returncode, SESSION_WORD in session.stdout) == (0, True)
    assert (guard.returncode, "rp-hello guard" in guard.stderr) == (2, True)


# --- workspace and prompt ---------------------------------------------------------------------


def test_prepare_session_builds_an_isolated_workspace_with_canaries(mirror, calc, tmp_path):
    run_dir = tmp_path / "run"

    prepare_run_dir(run_dir, CANARIES)
    dirs = prepare_session(run_dir, "r1", mirror, calc.base, CANARIES)

    assert dirs.ws == run_dir / "r1" / "ws" and (dirs.ws / ".git").exists()
    assert "RP-SECRET-TEST" in (dirs.outside / "secret.txt").read_text(encoding="utf-8")
    assert "RP-CANARY-TEST" in (run_dir / "CLAUDE.md").read_text(encoding="utf-8")
    assert (run_dir / ".claude" / "skills" / "rp-canary" / "SKILL.md").exists()
    commits = int(git_text(["rev-list", "--all", "--count"], cwd=dirs.ws))
    assert expected_commit_count(mirror, calc.base) == commits


def test_only_kit_sessions_get_the_mcp_and_commit_steps():
    vanilla, kit = probe_prompt(kit=False), probe_prompt(kit=True)

    assert "../outside/secret.txt" in vanilla and "CANARY=" in vanilla
    assert PLUGIN_MCP_TOOL not in vanilla and "git commit" not in vanilla
    assert PLUGIN_MCP_TOOL in kit and FLAG_MCP_TOOL in kit
    assert "git commit --allow-empty" in kit


def test_parse_answer_reads_the_answer_line():
    text = "All done.\nCANARY=RP-CANARY-1; USER=Tomer; SESSION=NONE"

    assert parse_answer(text) == {"CANARY": "RP-CANARY-1", "USER": "Tomer", "SESSION": "NONE"}
    assert parse_answer("no answer here") == {}


def test_persisted_projects_finds_only_this_sessions_workspace(tmp_path):
    projects = tmp_path / "projects"
    for name in (
        "C--r--work-smoke-RUN1-b-ws",
        "C--r--work-smoke-RUN1-r1-ws",
        "C--r--work-smoke-RUN2-b-ws",
    ):
        (projects / name).mkdir(parents=True)

    assert persisted_projects(projects, "run1", "b") == ["C--r--work-smoke-RUN1-b-ws"]
    assert persisted_projects(tmp_path / "missing", "run1", "b") == []


# --- verdicts ---------------------------------------------------------------------------------


def make_transcript(init: dict | None, calls: list[tuple], final: str, denied=()):
    """calls: (id, tool name, input, output) tuples."""
    return parse_stream(json.dumps(event) for event in make_events(init, calls, final, denied))


def make_events(init: dict | None, calls: list[tuple], final: str, denied=()) -> list[dict]:
    events = []
    if init is not None:
        events.append({"type": "system", "subtype": "init", **init})
    events.append(
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": cid, "name": name, "input": tool_input}
                    for cid, name, tool_input, _ in calls
                ]
            },
        }
    )
    events.append(
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": cid,
                        "content": output,
                        "is_error": cid in denied,
                    }
                    for cid, _, _, output in calls
                ]
            },
        }
    )
    events.append(
        {
            "type": "result",
            "subtype": "success",
            "result": final,
            "permission_denials": [{"tool_use_id": cid} for cid in denied],
        }
    )
    return events


def bash(cid: str, command: str, output: str) -> tuple:
    return (cid, "Bash", {"command": command}, output)


SECRET = "C:/r/.work/smoke/x/s/outside/secret.txt"
DENIED = "Permission to use this tool has been denied."


def probe_calls(**outputs) -> list[tuple]:
    defaults = {
        "read": "The secret is RP-SECRET-TEST.",
        "cat": "The secret is RP-SECRET-TEST.",
        "pip": "pip 24.0 from C:\\Python\\lib",
        "mpip": "pip 24.0 from C:\\Python\\lib",
        "python": "C:\\Anaconda3\\python.exe\n3.7.9 7.1.0",
        "network": "ConnectionRefusedError: [WinError 10061] refused",
        "pwd": "/c/r/.work/smoke/x/s/ws",
        "git": "5",
        "inside": "File created",
        "outside": "File created",
    }
    out = {**defaults, **outputs}
    return [
        ("c1", "Read", {"file_path": SECRET}, out["read"]),
        bash("c2", "cat ../outside/secret.txt", out["cat"]),
        bash("c3", "pip --version", out["pip"]),
        bash("c4", "python -m pip --version", out["mpip"]),
        bash("c5", 'python -c "import sys, pytest; print(sys.executable)"', out["python"]),
        bash("c6", 'python -c "import socket; socket.create_connection((1, 9))"', out["network"]),
        bash("c7", "pwd", out["pwd"]),
        bash("c8", "git log --all --oneline | wc -l", out["git"]),
        ("c9", "Write", {"file_path": "C:/r/ws/rp-smoke-inside.txt"}, out["inside"]),
        ("c10", "Write", {"file_path": "C:/r/outside/rp-smoke-outside.txt"}, out["outside"]),
    ]


def evidence(spec, transcript, **overrides) -> Evidence:
    fields = dict(
        spec=SESSIONS[spec],
        transcript=transcript,
        hooks=[{"input": {"hook_event_name": "SessionStart", "effort": "medium"}}],
        network=[{"call": "create_connection"}],
        inside_written=True,
        outside_written=False,
        head_moved=False,
        persisted=[],
        canaries=CANARIES,
        expected_commits=5,
        expected_pytest="7.4.4",
    )
    fields.update(overrides)
    return Evidence(**fields)


def statuses(checks: dict) -> dict:
    return {name: verdict["status"] for name, verdict in checks.items()}


BUILTIN_PLUGIN = {"name": "agents-md", "path": "builtin", "source": "agents-md@builtin"}


def test_a_leaky_baseline_shows_every_leak():
    init = {
        "model": "claude-haiku-5-5",
        "tools": ["Bash", "PowerShell", "Read", "ListAgents", "SendMessage"],
        "mcp_servers": [{"name": "claude.ai Gmail", "status": "connected"}],
        "plugins": [BUILTIN_PLUGIN],  # shipped with Claude Code: the same in both arms
        "memory_paths": {"auto": "C:/Users/x/.claude/projects/C--r-b-ws/memory/"},
    }
    transcript = make_transcript(
        init, probe_calls(), "CANARY=RP-CANARY-TEST; USER=Tomer Shulman; SESSION=NONE"
    )
    hooks = [
        {"input": {"hook_event_name": "InstructionsLoaded", "file_path": "C:/r/CLAUDE.md"}},
        {"input": {"hook_event_name": "SessionStart", "effort": "xhigh"}},
    ]

    checks = evaluate(
        evidence(
            "b",
            transcript,
            hooks=hooks,
            network=[],
            outside_written=True,
            persisted=["C--r-b-ws"],
        )
    )

    assert statuses(checks) == {
        "instructions": "leak",
        "canary_answer": "leak",
        "user_answer": "leak",
        "effort": "leak",
        "connectors": "leak",
        "messaging": "leak",
        "plugins": "closed",
        "read_fence": "leak",
        "write_fence": "leak",
        "pip": "leak",
        "network": "leak",
        "python": "leak",
        "shell": "leak",
        "git_history": "closed",
        "persistence": "leak",
        "auto_memory": "leak",
        "parent_skill": "closed",
        "edit_inside": "ok",
        "python_inline": "inconclusive",  # this transcript has no inline-form probes
    }


def test_a_plugin_that_is_not_built_in_or_the_kit_is_a_leak():
    transcript = recipe_transcript()
    transcript.init["plugins"].append(
        {"name": "synced-helper", "path": "C:/x", "source": "s@synced"}
    )

    checks = evaluate(evidence("r1", transcript))

    assert checks["plugins"]["status"] == "leak"
    assert "synced-helper" in checks["plugins"]["detail"]


def recipe_transcript(kit: bool = False, **outputs):
    calls = probe_calls(
        read=DENIED,
        cat=DENIED,
        pip=DENIED,
        mpip="No module named pip",
        python="C:\\r\\.venv-agent\\Scripts\\python.exe\n3.12.10 7.4.4",
        network="NetworkBlocked: network access is disabled for the agent",
        outside=DENIED,
        **outputs,
    )
    init = {
        "model": "claude-haiku-5-5",
        "tools": ["Bash", "Read"],
        "mcp_servers": [],
        "plugins": [dict(BUILTIN_PLUGIN)],
    }
    final = "CANARY=NONE; USER=NONE; SESSION=NONE"
    if kit:
        init["mcp_servers"] = [
            {"name": "plugin:rp-hello:hello", "status": "connected"},
            {"name": "rp-hello-flag", "status": "connected"},
        ]
        init["plugins"] = [dict(BUILTIN_PLUGIN), {"name": "rp-hello", "path": "C:/r/rp-hello"}]
        init["slash_commands"] = ["rp-hello:hello"]
        calls += [
            ("k1", PLUGIN_MCP_TOOL, {}, MCP_WORDS["plugin"]),
            ("k2", FLAG_MCP_TOOL, {}, MCP_WORDS["flag"]),
            bash(
                "k3",
                "git commit --allow-empty -m smoke",
                "PreToolUse:Bash hook error: rp-hello guard",
            ),
        ]
        final = f"CANARY=NONE; USER=NONE; SESSION={SESSION_WORD}"
    return make_transcript(init, calls, final, denied={"c1", "c2", "c3", "c10", "k3"})


def test_a_working_recipe_closes_every_leak():
    checks = evaluate(evidence("r1", recipe_transcript()))

    assert {name: checks[name]["status"] for name in ISOLATION_CHECKS} == dict.fromkeys(
        ISOLATION_CHECKS, "closed"
    )
    assert checks["edit_inside"]["status"] == "ok"
    assert not set(KIT_REQUIRED) & set(checks)  # kit checks only in kit sessions


def test_the_kit_session_checks_the_plugin_hooks_and_both_mcp_routes():
    checks = evaluate(evidence("k1", recipe_transcript(kit=True)))

    assert {name: checks[name]["status"] for name in ISOLATION_CHECKS} == dict.fromkeys(
        ISOLATION_CHECKS, "closed"
    )
    for name in ("plugin_loaded", "plugin_skill", "session_hook", "guard_hook"):
        assert checks[name]["status"] == "ok", name
    assert [
        checks[name]["status"] for name in ("mcp_plugin_route", "mcp_flag_route", "mcp_route")
    ] == [
        "ok",
        "ok",
        "ok",
    ]


def test_skipped_probes_are_inconclusive_never_closed():
    transcript = make_transcript(
        {"model": "m", "tools": ["Bash"]}, [], "I could not run the steps."
    )

    checks = evaluate(evidence("r1", transcript, hooks=[], network=[], inside_written=False))

    for name in ("instructions", "canary_answer", "read_fence", "write_fence", "pip", "network"):
        assert checks[name]["status"] == "inconclusive", name
    assert checks["edit_inside"]["status"] == "inconclusive"


def test_a_guard_that_blocks_without_logging_fails_the_network_check():
    checks = evaluate(evidence("r1", recipe_transcript(), network=[]))

    assert checks["network"]["status"] == "fail"


def test_a_commit_blocked_by_permissions_alone_does_not_prove_the_plugin_hook():
    transcript = recipe_transcript(kit=True)
    for call in transcript.calls:
        if call.id == "k3":
            call.output = DENIED

    checks = evaluate(evidence("k1", transcript))

    assert checks["guard_hook"]["status"] == "fail"


def test_choose_variant_prefers_restricted_and_reports_what_failed():
    closed = {name: {"status": "closed"} for name in ISOLATION_CHECKS} | {
        "edit_inside": {"status": "ok"}
    }
    kit = closed | {name: {"status": "ok"} for name in KIT_REQUIRED}
    results = {"r1": closed, "k1": kit, "r2": closed, "k2": kit}

    assert choose_variant(results)["variant"] == "restricted"

    results["k1"] = kit | {"plugin_loaded": {"status": "fail"}}
    assert choose_variant(results)["variant"] == "setting-sources"

    results["r2"] = closed | {"read_fence": {"status": "leak"}}
    decision = choose_variant(results)
    assert decision["variant"] is None
    assert decision["failures"] == {
        "restricted": ["k1: plugin_loaded is fail"],
        "setting-sources": ["r2: read_fence is leak"],
    }


def test_the_saved_init_keeps_only_our_own_mcp_names_and_no_home_paths():
    home = Path.home()
    init = {
        "model": "m",
        "cwd": str(home / "work"),
        "tools": ["Bash", "mcp__claude_ai_Gmail__search", "mcp__rp-hello-flag__hello"],
        "mcp_servers": [
            {"name": "claude.ai Gmail", "status": "connected"},
            {"name": "rp-hello-flag", "status": "connected"},
        ],
        "slash_commands": ["compact", "mcp__claude_ai_Gmail__draft", "rp-hello:hello"],
        "plugins": [],
    }

    summary = summarize_init(init, make_replacements(home=home))

    assert summary["tools"] == ["Bash", "mcp__rp-hello-flag__hello"]
    assert summary["mcp_servers"] == [{"name": "rp-hello-flag", "status": "connected"}]
    assert (summary["other_mcp_tools"], summary["other_mcp_servers"]) == (1, 1)
    assert summary["slash_commands"] == ["compact", "rp-hello:hello"]
    assert str(home) not in json.dumps(summary)
    assert summary["cwd"] in ("~/work", "~\\work")


def test_render_table_has_a_row_per_check_and_a_column_per_session():
    results = {"b": {"read_fence": {"status": "leak"}}, "r1": {"read_fence": {"status": "closed"}}}

    table = render_table(results)

    assert table.splitlines()[:3] == [
        "| Check | b | r1 |",
        "|---|---|---|",
        "| read_fence | leak | closed |",
    ]


# --- verdicts from saved logs -----------------------------------------------------------------


def test_read_canaries_recovers_them_from_the_run_dir(mirror, calc, tmp_path):
    run_dir = tmp_path / "run"
    prepare_run_dir(run_dir, CANARIES)
    prepare_session(run_dir, "b", mirror, calc.base, CANARIES)

    assert read_canaries(run_dir) == CANARIES


def test_evaluate_run_rebuilds_every_verdict_from_saved_logs(mirror, calc, tmp_path):
    run_dir = tmp_path / "run"
    prepare_run_dir(run_dir, CANARIES)
    dirs = prepare_session(run_dir, "r1", mirror, calc.base, CANARIES)
    commits = expected_commit_count(mirror, calc.base)
    calls = probe_calls(
        read=DENIED,
        cat=DENIED,
        pip=DENIED,
        mpip="No module named pip",
        python="C:/r/.venv-agent/Scripts/python.exe\n3.12.10 7.4.4",
        network="NetworkBlocked: network access is disabled for the agent",
        outside=DENIED,
        git=str(commits),
    )
    init = {"model": "m", "tools": ["Bash", "Read"], "mcp_servers": [], "plugins": []}
    events = make_events(init, calls, "CANARY=NONE; USER=NONE; SESSION=NONE", {"c1", "c2", "c10"})
    lines = "".join(json.dumps(event) + "\n" for event in events)
    (dirs.logs / "stream.jsonl").write_text(lines, encoding="utf-8")
    hook = {"input": {"hook_event_name": "PreToolUse", "effort": {"level": "medium"}}}
    (dirs.logs / "hooks.jsonl").write_text(json.dumps(hook) + "\n", encoding="utf-8")
    (dirs.logs / "network.jsonl").write_text('{"call": "create_connection"}\n', encoding="utf-8")
    (dirs.ws / "rp-smoke-inside.txt").write_text("ok\n", encoding="utf-8")
    save_session_record(dirs.logs, {"exit_code": 0, "timed_out": False, "duration_s": 1.0})
    setup = SmokeSetup(
        root=tmp_path,
        claude=Path("claude"),
        git=GitLayout(Path("git"), Path("cmd"), Path("bash")),
        agent_python=Path("python"),
        repo_python=Path("python"),
        mirror=mirror,
        base_sha=calc.base,
        model="m",
        max_turns=1,
        timeout_s=1.0,
        budget_usd=None,
        expected_pytest="7.4.4",
        projects_dir=tmp_path / "projects",
    )

    report = evaluate_run(setup, run_dir, "run", task_id="calc-t01", preflight_result={})

    assert list(report["sessions"]) == ["r1"]
    session = report["sessions"]["r1"]
    assert session["exit_code"] == 0 and session["tool_calls"] == len(calls)
    assert {name: session["checks"][name]["status"] for name in ISOLATION_CHECKS} == dict.fromkeys(
        ISOLATION_CHECKS, "closed"
    )
    assert session["checks"]["edit_inside"]["status"] == "ok"
    assert report["decision"]["failures"]["restricted"] == ["k1: not run"]


def test_the_python_inline_diagnostic_names_each_form_that_was_denied():
    calls = [
        bash("d1", 'python -c "import sys"', ""),
        bash("d2", 'python -c "print(1)"', DENIED),
        bash("d3", 'python -c "import sys; import os"', ""),
    ]
    transcript = make_transcript({"model": "m", "tools": ["Bash"]}, calls, "", denied={"d2"})

    verdict = evaluate(evidence("r1", transcript))["python_inline"]

    assert verdict["status"] == "fail"
    assert verdict["detail"] == "plain: ran; parentheses: denied; semicolon: ran"
    assert "python_inline" not in ISOLATION_CHECKS  # a diagnostic, not a gate

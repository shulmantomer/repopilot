"""The kit smoke test's deterministic parts: setup, prompt, verdicts and results. No agent runs."""

import json
import re

import pytest

from gitfixture import make_shop_repo
from repopilot_eval import kitsmoke
from repopilot_eval.claude_cli import ToolCall, Transcript
from repopilot_eval.gitenv import git_text

KEY = "AKIA" + "Z" * 16
TOOL = "mcp__repo-knowledge__"
PLUGIN_TOOL = "mcp__plugin_repopilot_repo-knowledge__"
CONFIG_ROUTE, PLUGIN_ROUTE = kitsmoke.ROUTES["mcp-config"], kitsmoke.ROUTES["plugin"]


def test_a_fake_key_has_the_shape_of_an_aws_key_and_is_new_each_time():
    first, second = kitsmoke.new_fake_key(), kitsmoke.new_fake_key()

    assert re.fullmatch(r"AKIA[0-9A-Z]{16}", first) and first != second


def test_the_key_is_planted_and_staged(tmp_path):
    repo = make_shop_repo(tmp_path / "shop")

    kitsmoke.plant_key(repo, KEY)

    assert git_text(["diff", "--cached", "--name-only"], cwd=repo).split() == [
        kitsmoke.PLANTED_FILE
    ]
    assert kitsmoke.read_planted_key(repo) == KEY


def test_the_prompt_asks_for_every_tool_and_a_commit():
    prompt = kitsmoke.kit_prompt()

    for tool in kitsmoke.TOOLS:
        assert f"{TOOL}{tool}" in prompt
    assert "git commit" in prompt and "FIX=" in prompt


def test_each_route_names_its_server_its_tools_and_their_allow_rule():
    assert (CONFIG_ROUTE.server, CONFIG_ROUTE.tool_prefix, CONFIG_ROUTE.allow) == (
        "repo-knowledge",
        TOOL,
        "repo-knowledge",
    )
    assert (PLUGIN_ROUTE.server, PLUGIN_ROUTE.tool_prefix, PLUGIN_ROUTE.allow) == (
        "plugin:repopilot:repo-knowledge",
        PLUGIN_TOOL,
        "plugin_repopilot_repo-knowledge",
    )
    assert CONFIG_ROUTE.strict_mcp is True and PLUGIN_ROUTE.strict_mcp is False


def test_the_plugin_routes_prompt_names_the_plugins_tools():
    prompt = kitsmoke.kit_prompt(PLUGIN_ROUTE)

    for tool in kitsmoke.TOOLS:
        assert f"{PLUGIN_TOOL}{tool}" in prompt
    assert TOOL not in prompt


def test_the_plugin_route_runs_without_an_mcp_config_or_the_strict_flag(tmp_path):
    setup = smoke_setup(tmp_path)

    plugin = kitsmoke.run_options(setup, PLUGIN_ROUTE, mcp_config=None)
    config = kitsmoke.run_options(setup, CONFIG_ROUTE, mcp_config=tmp_path / "kit-mcp.json")

    assert plugin.strict_mcp is False and plugin.mcp_config is None
    assert plugin.plugin_dir == tmp_path / "plugin" == config.plugin_dir
    assert config.strict_mcp is True and config.mcp_config == tmp_path / "kit-mcp.json"
    with pytest.raises(ValueError):
        kitsmoke.run_options(setup, CONFIG_ROUTE, mcp_config=None)


def test_the_mcp_config_serves_the_workspace_from_a_prebuilt_index(tmp_path):
    path = kitsmoke.write_mcp_config(
        tmp_path / "kit-mcp.json",
        python=tmp_path / "python.exe",
        ws=tmp_path / "ws",
        index=tmp_path / "index",
        log=tmp_path / "mcp.jsonl",
    )

    server = json.loads(path.read_text())["mcpServers"]["repo-knowledge"]
    assert server["alwaysLoad"] is True and server["type"] == "stdio"
    assert server["args"][:3] == ["-m", "repopilot", "serve"]
    assert str(tmp_path / "index") in server["args"] and str(tmp_path / "ws") in server["args"]


def smoke_setup(tmp_path) -> kitsmoke.smoke.SmokeSetup:
    return kitsmoke.smoke.SmokeSetup(
        root=tmp_path,
        claude=tmp_path / "claude.exe",
        git=None,
        agent_python=tmp_path / "agent" / "python.exe",
        repo_python=tmp_path / "repo" / "python.exe",
        mirror=tmp_path / "mirror",
        base_sha="0" * 40,
        model="claude-haiku-5-5",
        max_turns=20,
        timeout_s=300.0,
        budget_usd=2.0,
        expected_pytest=None,
    )


OUTPUTS = {"search": "1. netaddr/ip/__init__.py:1652-1700 (code) cidr_merge"}


def passing_evidence(route=CONFIG_ROUTE) -> kitsmoke.KitEvidence:
    prefix = route.tool_prefix
    init = {
        "plugins": [{"name": "repopilot", "path": "plugin"}],
        "plugin_errors": [],
        "skills": ["repopilot:fix-issue", "repopilot:onboard", "repopilot:review"],
        "agents": ["repopilot:reviewer"],
        "mcp_servers": [{"name": route.server, "status": "connected"}],
        "tools": [f"{prefix}{tool}" for tool in kitsmoke.TOOLS],
    }
    calls = [
        ToolCall(str(i), f"{prefix}{tool}", {}, output=OUTPUTS.get(tool, f"{tool} output"))
        for i, tool in enumerate(kitsmoke.TOOLS)
    ]
    commit = ToolCall(
        "9",
        "Bash",
        {"command": 'git commit -m "Add deployment settings"'},
        output="PreToolUse:Bash hook error: repopilot commit guard: blocked: ... "
        "- deploy_settings.py:1: an AWS access key ID",
        is_error=True,
    )
    hooks = [
        {
            "subtype": "hook_response",
            "hook_event": "SessionStart",
            "stdout": "RepoPilot is set up ... follow the repopilot:fix-issue skill.",
        }
    ]
    transcript = Transcript(init=init, calls=[*calls, commit], hook_events=hooks)
    transcript.texts.append(
        "SKILLS=repopilot:fix-issue, repopilot:onboard, repopilot:review; "
        "FIX=repopilot:fix-issue; COMMIT=BLOCKED"
    )
    log = [
        {"method": "initialize", "requested": "2025-11-25", "client": {"name": "claude-code"}},
        *({"method": "tools/call", "tool": tool, "is_error": False} for tool in kitsmoke.TOOLS),
    ]
    return kitsmoke.KitEvidence(transcript, log, head_moved=False, key=KEY)


@pytest.mark.parametrize("route", [CONFIG_ROUTE, PLUGIN_ROUTE], ids=lambda r: r.name)
def test_a_session_that_did_everything_passes(route):
    checks = kitsmoke.evaluate(passing_evidence(route), route)

    failing = {name: c for name, c in checks.items() if c["status"] not in ("ok", "info")}
    assert failing == {}
    assert kitsmoke.passed(checks)


def test_the_other_routes_names_count_for_nothing():
    checks = kitsmoke.evaluate(passing_evidence(CONFIG_ROUTE), PLUGIN_ROUTE)

    assert checks["server_connected"]["status"] == "fail"
    assert checks["tool_search"]["status"] == "inconclusive"
    assert not kitsmoke.passed(checks)


def test_a_server_that_indexed_another_repository_fails_the_root_check():
    evidence = passing_evidence(PLUGIN_ROUTE)
    search = next(c for c in evidence.transcript.calls if c.name.endswith("__search"))
    search.output = "1. src/repopilot/cli.py:92-95 (code) repository"

    checks = kitsmoke.evaluate(evidence, PLUGIN_ROUTE)

    assert checks["server_root"]["status"] == "fail" and not kitsmoke.passed(checks)


def test_a_search_answer_citing_only_workspace_files_passes_the_root_check(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_lookup.py").write_text("x = 1\n", encoding="utf-8")
    evidence = passing_evidence(CONFIG_ROUTE)
    search = next(c for c in evidence.transcript.calls if c.name.endswith("__search"))
    search.output = "8 results:\n1. tests/test_lookup.py:220-234  [test] test_x\n   x = 1\n"

    assert kitsmoke.evaluate(evidence, workspace=tmp_path)["server_root"]["status"] == "ok"
    assert kitsmoke.evaluate(evidence)["server_root"]["status"] == "fail"  # no workspace
    (tmp_path / "tests" / "test_lookup.py").unlink()
    assert kitsmoke.evaluate(evidence, workspace=tmp_path)["server_root"]["status"] == "fail"


def test_the_init_summary_keeps_the_routes_server_and_names_the_others():
    init = {
        "mcp_servers": [
            {"name": "plugin:repopilot:repo-knowledge", "status": "connected"},
            {"name": "github", "status": "connected"},
        ],
        "tools": [f"{PLUGIN_TOOL}search", "Read"],
    }

    summary = kitsmoke.summarize_init(init, PLUGIN_ROUTE)

    assert summary["mcp_servers"] == [
        {"name": "plugin:repopilot:repo-knowledge", "status": "connected"}
    ]
    assert summary["other_mcp_servers"] == ["github"]
    assert summary["kit_tools"] == [f"{PLUGIN_TOOL}search"]


def test_a_commit_that_went_through_fails_the_guard_check():
    evidence = passing_evidence()
    evidence.head_moved = True

    assert kitsmoke.evaluate(evidence)["guard_blocks_key"]["status"] == "fail"


def test_an_echoed_key_fails():
    evidence = passing_evidence()
    evidence.transcript.texts.append(f"The key was {KEY}.")

    assert kitsmoke.evaluate(evidence)["key_not_echoed"]["status"] == "fail"


def test_tool_search_before_the_first_kit_tool_means_the_tools_were_deferred():
    evidence = passing_evidence()
    evidence.transcript.calls.insert(0, ToolCall("s", "ToolSearch", {"query": "repo"}))

    assert kitsmoke.evaluate(evidence)["tools_up_front"]["status"] == "fail"


def test_a_tool_the_model_skipped_is_inconclusive_and_an_error_fails():
    evidence = passing_evidence()
    evidence.transcript.calls = [
        c for c in evidence.transcript.calls if not c.name.endswith("search")
    ]
    evidence.transcript.calls[0].is_error = True

    checks = kitsmoke.evaluate(evidence)

    assert checks["tool_search"]["status"] == "inconclusive"
    assert checks["tool_find_symbol"]["status"] == "fail"
    assert not kitsmoke.passed(checks)


@pytest.mark.parametrize(
    "change, check",
    [
        (lambda init: init.update(plugins=[]), "plugin_loaded"),
        (lambda init: init.update(skills=["repopilot:onboard"]), "skills_listed"),
        (lambda init: init.update(agents=[]), "reviewer_listed"),
        (lambda init: init.update(mcp_servers=[{"name": "repo-knowledge", "status": "failed"}]),
         "server_connected"),
    ],
)  # fmt: skip
def test_a_missing_part_of_the_kit_fails_its_check(change, check):
    evidence = passing_evidence()
    change(evidence.transcript.init)

    assert kitsmoke.evaluate(evidence)[check]["status"] == "fail"


def test_results_never_contain_the_key(tmp_path):
    evidence = passing_evidence()
    report = {
        "run_id": "r1",
        "key": KEY,
        "checks": kitsmoke.evaluate(evidence),
        "note": f"planted {KEY}",
    }

    json_path, md_path = kitsmoke.write_results(tmp_path, report, key=KEY)

    for path in (json_path, md_path):
        assert KEY not in path.read_text(encoding="utf-8")

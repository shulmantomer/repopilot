"""The Q&A smoke test's deterministic parts: staging, the scaffold, environment, command, summary.

No agent runs: claude plugin eval is never started here.
"""

import json
import os
import shutil
from pathlib import Path

import pytest

from gitfixture import make_calc_repo
from repopilot_eval import qasmoke
from repopilot_eval.agentenv import GitLayout, git_layout
from repopilot_eval.gitenv import git_text

REPO_ROOT = Path(__file__).resolve().parents[1]
CASE = "g10-is-global"


def repo_with_the_kit(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(REPO_ROOT / "plugin", root / "plugin")
    shutil.copytree(REPO_ROOT / qasmoke.CASES_DIR, root / qasmoke.CASES_DIR)
    return root


def files_under(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_the_staged_plugin_differs_from_the_kit_only_in_its_python_launcher(tmp_path):
    root = repo_with_the_kit(tmp_path)
    python, log = tmp_path / "venv" / "python.exe", tmp_path / "logs" / "mcp.jsonl"

    deviations = qasmoke.stage_plugin(root, tmp_path / "plugin", python=python, server_log=log)

    original, staged = files_under(root / "plugin"), files_under(tmp_path / "plugin")
    changed = sorted(name for name in original if original[name] != staged.get(name))
    assert changed == [".mcp.json", "hooks/hooks.json"] and set(staged) == set(original)
    server = json.loads(staged[".mcp.json"])["mcpServers"]["repo-knowledge"]
    assert server["command"] == str(python) and server["args"][-2:] == ["--log", str(log)]
    assert server["alwaysLoad"] is True
    hooks = staged["hooks/hooks.json"].decode("utf-8")
    assert "REPOPILOT_PYTHON" not in hooks and hooks.count(python.as_posix()) == 2
    assert len(deviations) == 2


def test_staging_refuses_a_plugin_whose_launcher_isnt_the_one_it_replaces(tmp_path):
    root = repo_with_the_kit(tmp_path)
    mcp = root / "plugin" / ".mcp.json"
    mcp.write_text(mcp.read_text(encoding="utf-8").replace("python3", "python"), encoding="utf-8")

    with pytest.raises(ValueError, match="launcher"):
        qasmoke.stage_plugin(
            root, tmp_path / "plugin", python=tmp_path / "p.exe", server_log=tmp_path / "l"
        )


def test_the_committed_scaffold_is_a_template_and_staging_fills_it_in(tmp_path):
    root = repo_with_the_kit(tmp_path)
    committed = (REPO_ROOT / qasmoke.CASES_DIR / CASE / qasmoke.SCAFFOLD).read_text("utf-8")
    mirror = tmp_path / "mirror.git"

    staged = qasmoke.stage_case(root, CASE, tmp_path / "evals", mirror=mirror, commit="c" * 40)

    text = (staged / qasmoke.SCAFFOLD).read_bytes().decode("utf-8")
    assert "@MIRROR@" in committed and "@COMMIT@" in committed and ":/" not in committed
    assert "@MIRROR@" not in text and "@COMMIT@" not in text and "\r" not in text
    assert f'"{mirror.as_posix()}"' in text and f'"{"c" * 40}"' in text
    original, copied = files_under(root / qasmoke.CASES_DIR / CASE), files_under(staged)
    assert {n for n in original if original[n] != copied[n]} == {qasmoke.SCAFFOLD}


def git_bash() -> Path | None:
    git = shutil.which("git")
    try:
        return git_layout(Path(git)).bash if git else None
    except FileNotFoundError:
        return None


@pytest.mark.skipif(git_bash() is None, reason="no Git Bash")
def test_the_filled_in_scaffold_checks_out_the_commit_without_a_remote(tmp_path):
    calc = make_calc_repo(tmp_path / "calc")
    head = git_text(["rev-parse", "master"], cwd=calc.path).strip()
    root = repo_with_the_kit(tmp_path)
    staged = qasmoke.stage_case(root, CASE, tmp_path / "evals", mirror=calc.path, commit=head)

    checked = qasmoke.check_scaffold(git_bash(), staged / qasmoke.SCAFFOLD, tmp_path / "ws")

    assert checked["head"] == head and checked["remotes"] == "" and checked["exit_code"] == 0


@pytest.mark.skipif(
    os.name != "nt", reason="the eval environment is a Windows one (';' PATH, SystemRoot)"
)
def test_the_eval_environment_puts_git_bash_first_and_locks_updates(tmp_path):
    git = GitLayout(
        tmp_path / "Git/cmd/git.exe", tmp_path / "Git/cmd", tmp_path / "Git/bin/bash.exe"
    )
    base = {
        "PATH": r"C:\Windows\System32;C:\Users\x\AppData\Local\Microsoft\WindowsApps",
        "SystemRoot": r"C:\Windows",
        "USERPROFILE": r"C:\Users\x",
        "REPOPILOT_PYTHON": r"C:\x\python.exe",
        "CLAUDECODE": "1",
    }

    env, dropped = qasmoke.eval_environment(base, git=git)

    path = env["PATH"].split(";")
    assert path[:2] == [str(tmp_path / "Git/bin"), str(tmp_path / "Git/cmd")]
    assert not any("WindowsApps" in entry for entry in path)
    assert env["DISABLE_UPDATES"] == "1" and env["DISABLE_AUTOUPDATER"] == "1"
    assert env["CLAUDE_CODE_GIT_BASH_PATH"] == str(tmp_path / "Git/bin/bash.exe")
    assert "REPOPILOT_PYTHON" not in env and "CLAUDECODE" in dropped


def test_the_eval_command_runs_the_real_server_locally_and_publishes_nothing():
    command = qasmoke.eval_command(
        Path("C/claude.exe"),
        Path("W/plugin"),
        Path("W/results"),
        model="claude-haiku-5-5",
        judge_model="claude-haiku-5-5",
        runs=1,
    )

    assert command == [
        str(Path("C/claude.exe")),
        "plugin",
        "eval",
        str(Path("W/plugin")),
        "--runs",
        "1",
        "--model",
        "claude-haiku-5-5",
        "--judge-model",
        "claude-haiku-5-5",
        "--mocks",
        "off",
        "--allow-tools",
        "mcp__plugin_repopilot_repo-knowledge__*",
        "--scaffold",
        "--trust-plugin",
        "--no-publish",
        "--threshold",
        "0",
        "--max-cost-usd",
        "5",
        "--output-dir",
        str(Path("W/results")),
    ]


def grader(name: str, *, scored: bool = True) -> dict:
    # The keys 2.1.283 wrote in run 20261011-152153-b5e531.
    return {
        "name": name,
        "passed": True,
        "weight": 1,
        "explanation": "...",
        "withOnly": not scored,
        "scored": scored,
        "judgeVotes": None,
        "evidence": "...",
    }


def run(graders: list[dict]) -> dict:
    return {
        "score": 1.0,
        "passed": True,
        "turns": 6,
        "costUsd": 0.2,
        "judgeCostUsd": 0.01,
        "durationSeconds": 18,
        "startedAt": "2026-10-11T12:22:00Z",
        "error": None,
        "tracePath": "<tmp>/trace.jsonl",
        "skippedPaidGraders": False,
        "graders": graders,
    }


AGGREGATE = {  # the top-level, case and run keys as 2.1.283 wrote them
    "schemaVersion": 1,
    "claudeVersion": "2.1.283",
    "startedAt": "2026-10-11T12:21:55Z",
    "durationSeconds": 42,
    "costUsd": 0.61,
    "partial": False,
    "suite": {},
    "aggregates": {"overallScore": 1.0, "casesPassed": 1, "casesTotal": 1, "meanDelta": 0.0},
    "cases": [
        {
            "name": CASE,
            "dir": CASE,
            "graders": [],
            "aggregates": {"score": 1.0, "delta": 0.0},
            "arms": {
                "with": [run([grader("answer"), grader("used-kit-search", scored=False)])],
                "without": [run([grader("answer")])],
            },
        }
    ],
}


def test_the_summary_keeps_scores_graders_and_the_servers_calls():
    log = [
        {"method": "initialize"},
        {"method": "tools/call", "tool": "search"},
        {"method": "tools/call", "tool": "search"},
        {"method": "tools/call", "tool": "find_symbol"},
    ]

    summary = qasmoke.summarize(AGGREGATE, log)

    assert summary["claude_version"] == "2.1.283" and summary["partial"] is False
    case = summary["cases"][0]
    assert case["name"] == CASE and case["score"] == 1.0 and case["delta"] == 0.0
    kit = case["arms"]["with"][0]
    assert kit["score"] == 1.0 and kit["error"] is None and kit["turns"] == 6
    assert kit["graders"][1] == {"name": "used-kit-search", "passed": True, "scored": False}
    assert summary["server_calls"] == {"search": 2, "find_symbol": 1}


def test_the_summary_survives_fields_it_doesnt_know():
    summary = qasmoke.summarize({"schemaVersion": 1, "cases": [{"name": "x"}]}, [])

    assert summary["cases"] == [{"name": "x", "score": None, "delta": None, "arms": {}}]
    assert summary["server_calls"] == {}

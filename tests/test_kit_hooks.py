"""The plugin's hooks, run as Claude Code runs them: a subprocess with JSON on stdin."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from gitfixture import make_shop_repo
from repopilot_eval.gitenv import git

HOOKS = Path(__file__).resolve().parents[1] / "plugin" / "hooks"
FAKE_AWS_KEY = "AKIA" + "Q" * 16  # the shape of an AWS access key ID, obviously not one


def run_hook(script: str, data: dict, **env: str) -> subprocess.CompletedProcess:
    path = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    return subprocess.run(
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        env={**os.environ, "PATH": path, **env},
    )


def guard(cwd: Path, command: str, **env: str) -> subprocess.CompletedProcess:
    data = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(cwd),
    }
    return run_hook("commit_guard.py", data, **env)


def stage(repo: Path, rel: str, content: str) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(content)
    git(["add", rel], cwd=repo)


@pytest.fixture
def shop(tmp_path) -> Path:
    return make_shop_repo(tmp_path / "shop")


# --- the session context ----------------------------------------------------------------------


def test_the_session_context_names_the_tools_the_workflow_and_the_test_command(shop):
    data = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(shop)}

    result = run_hook("session_context.py", data, CLAUDE_PROJECT_DIR=str(shop))

    assert result.returncode == 0, result.stderr
    assert 3 <= len(result.stdout.splitlines()) <= 10
    for text in ("search", "find_symbol", "related_tests", "get_conventions"):
        assert text in result.stdout
    assert "repopilot:fix-issue" in result.stdout
    assert "python -m pytest" in result.stdout and "pyproject.toml" in result.stdout


def test_the_session_context_works_outside_a_project(tmp_path):
    data = {"hook_event_name": "SessionStart", "cwd": str(tmp_path)}

    result = run_hook("session_context.py", data, CLAUDE_PROJECT_DIR=str(tmp_path))

    assert result.returncode == 0 and "repopilot:fix-issue" in result.stdout


# --- the commit guard -------------------------------------------------------------------------


def test_commands_that_dont_commit_pass_untouched(shop):
    result = guard(shop, "git status && git log --oneline -3 && python -m pytest")

    assert result.returncode == 0 and result.stderr == ""


def test_a_staged_secret_blocks_the_commit_without_echoing_it(shop):
    stage(shop, "config/settings.py", f'AWS_KEY = "{FAKE_AWS_KEY}"\n')

    result = guard(shop, 'git commit -m "Add settings"')

    assert result.returncode == 2
    assert "an AWS access key ID" in result.stderr and "config/settings.py:1" in result.stderr
    assert FAKE_AWS_KEY not in result.stderr


def test_files_added_by_the_same_command_are_scanned(shop):
    (shop / "deploy.pem").write_text(
        "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----\n"
    )

    result = guard(shop, "git add -A && git commit -m wip")

    assert result.returncode == 2 and "a private key" in result.stderr


def test_a_commit_elsewhere_is_checked_where_it_happens(shop, tmp_path):
    stage(shop, "config/settings.py", f'KEY = "{FAKE_AWS_KEY}"\n')

    result = guard(tmp_path, f'git -C "{shop.as_posix()}" commit -m x')

    assert result.returncode == 2 and "an AWS access key ID" in result.stderr


def test_a_hard_coded_credential_is_blocked_but_a_placeholder_is_not(shop):
    stage(shop, "shop/settings.py", 'password = "changeme-please"\nAPI_KEY = "<your key>"\n')
    assert guard(shop, "git commit -m settings").returncode == 0

    stage(shop, "shop/settings.py", 'DB_PASSWORD = "Hq7-sRw2-Lp9x"\n')
    result = guard(shop, "git commit -m settings")

    assert result.returncode == 2 and "a hard-coded credential" in result.stderr


def test_failing_related_tests_block_the_commit(shop):
    stage(shop, "shop/util.py", "def fmt(value):\n    return str(value)\n")

    result = guard(shop, "git commit -m fmt")

    assert result.returncode == 2
    assert "tests/test_util.py::test_fmt" in result.stderr and "failed" in result.stderr


def test_passing_related_tests_let_the_commit_through(shop):
    stage(shop, "shop/util.py", 'def fmt(value):\n    return f"{value:.2f}"  # two decimals\n')

    result = guard(shop, "git commit -m fmt")

    assert result.returncode == 0, result.stderr


def test_tests_that_run_too_long_block_the_commit(shop):
    stage(shop, "tests/test_slow.py", "import time\n\n\ndef test_slow():\n    time.sleep(60)\n")

    result = guard(shop, "git commit -m slow", REPOPILOT_GUARD_TIMEOUT="3")

    assert result.returncode == 2 and "didn't finish within 3 s" in result.stderr


def test_the_guard_fails_closed_on_its_own_errors(tmp_path):
    result = guard(tmp_path, "git commit -m x")  # not a git repository

    assert result.returncode == 2 and "commit guard" in result.stderr

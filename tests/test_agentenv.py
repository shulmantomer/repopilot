import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from repopilot_eval.agentenv import (
    GUARD_DIR,
    RECIPE_EFFORT,
    GitLayout,
    agent_env_problems,
    agent_environment,
    agent_path,
    git_layout,
    inspect_python,
    pinned_version,
    recipe_environment,
    recipe_variables,
)

# What the Claude desktop app exports to the shells it starts (names from this laptop), plus
# variables that must never reach an eval run.
DESKTOP_VARS = {
    "CLAUDECODE": "1",
    "CLAUDE_CODE_SIMPLE": "1",
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
    "CLAUDE_CODE_SESSION_ID": "s",
    "CLAUDE_CODE_OAUTH_SCOPES": "x",
    "CLAUDE_CODE_ENTRYPOINT": "desktop",
    "MCP_CONNECTION_NONBLOCKING": "1",
    "DISABLE_AUTOUPDATER": "1",
    "HTTPS_PROXY": "http://proxy:3128",
    "PYTHONPATH": "C:\\somewhere",
}
SYSTEM_VARS = {
    "SystemRoot": "C:\\Windows",
    "ComSpec": "C:\\Windows\\system32\\cmd.exe",
    "PATHEXT": ".COM;.EXE",
    "TEMP": "C:\\Temp",
    "USERPROFILE": "C:\\Users\\someone",
    "APPDATA": "C:\\Users\\someone\\AppData\\Roaming",
    "LOCALAPPDATA": "C:\\Users\\someone\\AppData\\Local",
    "ProgramFiles": "C:\\Program Files",
}


def test_the_environment_keeps_only_system_variables_and_names_what_it_dropped():
    parent = {**DESKTOP_VARS, **SYSTEM_VARS, "Path": "C:\\Anaconda3;C:\\Windows\\System32"}

    env, dropped = agent_environment(parent, path=["A", "B"], extra={"EXTRA": "1"})

    assert set(env) == set(SYSTEM_VARS) | {"PATH", "EXTRA"}
    assert env["PATH"] == os.pathsep.join(["A", "B"])
    assert dropped == sorted(DESKTOP_VARS)  # names only; PATH is rebuilt, not dropped


def test_the_recipe_environment_puts_the_agent_python_first_and_adds_the_recipe(tmp_path):
    parent = {**DESKTOP_VARS, **SYSTEM_VARS, "Path": "C:\\Anaconda3"}
    layout = GitLayout(
        git=Path("G/cmd/git.exe"), cmd_dir=Path("G/cmd"), bash=Path("G/bin/bash.exe")
    )

    env, dropped = recipe_environment(
        parent,
        model="claude-haiku-5-5",
        agent_python=Path("A/Scripts/python.exe"),
        git=layout,
        repo_python=Path("R/python.exe"),
        network_log=tmp_path / "network.jsonl",
    )

    assert env["PATH"].split(os.pathsep)[:2] == [str(Path("A/Scripts")), str(Path("G/cmd"))]
    assert "C:\\Anaconda3" not in env["PATH"]
    assert env["DISABLE_UPDATES"] == "1" and env["CLAUDE_CODE_SUBAGENT_MODEL"] == "claude-haiku-5-5"
    assert "CLAUDE_CODE_SIMPLE" in dropped and "CLAUDE_CODE_SIMPLE" not in env


def test_recipe_variables_pin_every_isolation_setting(tmp_path):
    variables = recipe_variables(
        model="claude-haiku-5-5",
        git_bash=Path("G/bin/bash.exe"),
        repo_python=Path("R/python.exe"),
        network_log=tmp_path / "network.jsonl",
    )

    assert variables == {
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
        "CLAUDE_CODE_EFFORT_LEVEL": RECIPE_EFFORT,
        "CLAUDE_CODE_SUBAGENT_MODEL": "claude-haiku-5-5",
        "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1",
        "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "DISABLE_UPDATES": "1",  # Phase 3: no update path at all, not only the background one
        "CLAUDE_CODE_USE_POWERSHELL_TOOL": "0",
        "CLAUDE_CODE_GIT_BASH_PATH": str(Path("G/bin/bash.exe")),
        "REPOPILOT_PYTHON": str(Path("R/python.exe")),
        "RP_NETWORK_LOG": str(tmp_path / "network.jsonl"),
    }
    assert RECIPE_EFFORT == "medium"  # PROTOCOL v1, section 5


def test_agent_path_puts_the_agent_python_first_and_drops_duplicates():
    path = agent_path(
        agent_scripts=Path("V/Scripts"),
        git_cmd=Path("G/cmd"),
        system=[Path("W/System32"), Path("W"), Path("G/cmd")],
    )

    assert path == [Path("V/Scripts"), Path("G/cmd"), Path("W/System32"), Path("W")]


def test_git_layout_finds_git_bash_next_to_git(tmp_path):
    root = tmp_path / "Git"
    (root / "cmd").mkdir(parents=True)
    (root / "bin").mkdir()
    exe = ".exe" if os.name == "nt" else ""
    (root / "cmd" / f"git{exe}").write_bytes(b"")
    (root / "bin" / f"bash{exe}").write_bytes(b"")

    layout = git_layout(root / "cmd" / f"git{exe}")

    assert (layout.cmd_dir, layout.bash) == (root / "cmd", root / "bin" / f"bash{exe}")
    (root / "bin" / f"bash{exe}").unlink()
    with pytest.raises(FileNotFoundError):
        git_layout(root / "cmd" / f"git{exe}")


@pytest.mark.parametrize("env", ["mingw64", "ucrt64"])
def test_git_layout_maps_the_msys_copy_of_git_to_the_cmd_wrapper(tmp_path, env):
    root = tmp_path / "Git"
    for folder in ("cmd", "bin", f"{env}/bin"):
        (root / folder).mkdir(parents=True)
    exe = ".exe" if os.name == "nt" else ""
    for file in (f"cmd/git{exe}", f"bin/bash{exe}", f"{env}/bin/git{exe}"):
        (root / file).write_bytes(b"")

    layout = git_layout(root / env / "bin" / f"git{exe}")

    assert (layout.git, layout.cmd_dir, layout.bash) == (
        root / "cmd" / f"git{exe}",
        root / "cmd",
        root / "bin" / f"bash{exe}",
    )


def test_pinned_version_reads_an_exact_pin(tmp_path):
    requirements = tmp_path / "req.txt"
    requirements.write_text(
        "# pins\npytest==7.4.4\ncoverage==7.16.2  # comment\n", encoding="utf-8"
    )

    assert pinned_version(requirements, "pytest") == "7.4.4"
    assert pinned_version(requirements, "Coverage") == "7.16.2"
    assert pinned_version(requirements, "pip") is None


def test_agent_env_problems_name_each_missing_property():
    good = {"version": "3.12.10", "pytest": "7.4.4", "pip": False, "guard": True}
    assert agent_env_problems(good, python_version="3.12", pytest_version="7.4.4") == []

    bad = {"version": "3.7.9", "pytest": None, "pip": True, "guard": False}
    assert agent_env_problems(bad, python_version="3.12", pytest_version="7.4.4") == [
        "Python is 3.7.9, expected 3.12.x",
        "pytest is None, expected 7.4.4",
        "pip is installed, so the agent could install packages",
        "the network guard is not active",
    ]


def guarded_env(tmp_path, *, log: bool = True) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env["PYTHONPATH"] = str(GUARD_DIR)
    if log:
        env["RP_NETWORK_LOG"] = str(tmp_path / "network.jsonl")
    return env


def run_python(code: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60
    )


def test_inspect_python_sees_the_guard_only_when_it_is_installed(tmp_path):
    plain = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}

    without = inspect_python(Path(sys.executable), env=plain)
    with_guard = inspect_python(Path(sys.executable), env=guarded_env(tmp_path))

    assert without["version"] == sys.version.split()[0]
    assert (without["guard"], with_guard["guard"]) == (False, True)
    assert without["pip"] is True  # the development environment has pip


def test_the_guard_blocks_connections_and_lookups_and_logs_each_attempt(tmp_path):
    code = (
        "import socket\n"
        "calls = (lambda: socket.create_connection(('127.0.0.1', 9), timeout=1),\n"
        "         lambda: socket.getaddrinfo('example.com', 80))\n"
        "for call in calls:\n"
        "    try:\n"
        "        call()\n"
        "    except RuntimeError as exc:\n"
        "        print(type(exc).__name__)\n"
    )

    proc = run_python(code, guarded_env(tmp_path))

    assert proc.stdout.split() == ["NetworkBlocked", "NetworkBlocked"]
    lines = (tmp_path / "network.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["call"] for line in lines] == ["create_connection", "getaddrinfo"]


def test_a_blocked_attempt_is_not_an_oserror_so_retry_loops_cannot_swallow_it(tmp_path):
    code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('127.0.0.1', 9), timeout=1)\n"
        "except OSError:\n"
        "    print('swallowed')\n"
    )

    proc = run_python(code, guarded_env(tmp_path))

    assert "swallowed" not in proc.stdout
    assert "NetworkBlocked" in proc.stderr


def test_the_guard_keeps_pure_helpers_and_needs_no_log(tmp_path):
    proc = run_python(
        "import socket; print(socket.inet_aton('10.0.0.1').hex())", guarded_env(tmp_path, log=False)
    )

    assert proc.stdout.strip() == "0a000001"

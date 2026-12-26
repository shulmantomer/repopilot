"""The environment an eval agent runs in (ADR-001, ADR-005, PROTOCOL.md section 5).

Two parts:

* **Claude Code's own environment.** It is built from an allowlist, never inherited. Inside the
  Claude desktop app the parent environment carries variables such as ``CLAUDE_CODE_SIMPLE``
  (bare mode, which can't use the Pro login) and ``ANTHROPIC_BASE_URL``. Both arms get the
  same allowlisted variables plus the recipe variables.
* **The agent's Python** (``.venv-agent`` for netaddr; the repo spec's ``agent_venv``). It has
  the grader's pins, no pip, and a network guard installed as ``sitecustomize``. It is separate
  from the grader's ``.venv-<repo>``, so an agent can never change the environment its patch is
  graded in.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

GUARD_DIR = Path(__file__).resolve().parent / "agent_guard"
RECIPE_EFFORT = "medium"  # PROTOCOL v1, section 5

# Variables Claude Code and its tools need to start and to find the user's login. Everything
# else is dropped, including every CLAUDE_*, ANTHROPIC_*, proxy and PYTHON* variable.
SYSTEM_ALLOWLIST = frozenset(
    {
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "ALLUSERSPROFILE",
        "PUBLIC",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "OS",
        "USERNAME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
    }
)


def recipe_variables(
    *, model: str, git_bash: Path, repo_python: Path, network_log: Path
) -> dict[str, str]:
    """The isolation recipe's environment variables, identical in both arms."""
    return {
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
        "CLAUDE_CODE_EFFORT_LEVEL": RECIPE_EFFORT,
        "CLAUDE_CODE_SUBAGENT_MODEL": model,
        "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1",
        "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        # Blocks every update path, manual ones too: the version stays fixed (Phase 3, ADR-016).
        "DISABLE_UPDATES": "1",
        "CLAUDE_CODE_USE_POWERSHELL_TOOL": "0",
        "CLAUDE_CODE_GIT_BASH_PATH": str(git_bash),
        "REPOPILOT_PYTHON": str(repo_python),
        "RP_NETWORK_LOG": str(network_log),
    }


def recipe_environment(
    base: Mapping[str, str],
    *,
    model: str,
    agent_python: Path,
    git: GitLayout,
    repo_python: Path,
    network_log: Path,
) -> tuple[dict[str, str], list[str]]:
    """Claude Code's environment under the recipe: the allowlist, the agent's PATH, the recipe."""
    path = agent_path(
        agent_scripts=agent_python.parent, git_cmd=git.cmd_dir, system=system_dirs(base)
    )
    extra = recipe_variables(
        model=model, git_bash=git.bash, repo_python=repo_python, network_log=network_log
    )
    return agent_environment(base, path=path, extra=extra)


def agent_environment(
    base: Mapping[str, str],
    *,
    path: Sequence[str | Path],
    extra: Mapping[str, str] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Allowlisted copy of ``base`` with a new PATH, plus the names of the dropped variables."""
    env = {key: value for key, value in base.items() if key.upper() in SYSTEM_ALLOWLIST}
    dropped = sorted(
        key for key in base if key.upper() not in SYSTEM_ALLOWLIST and key.upper() != "PATH"
    )
    env["PATH"] = os.pathsep.join(str(entry) for entry in path)
    env.update(extra or {})
    return env, dropped


def agent_path(*, agent_scripts: Path, git_cmd: Path, system: Sequence[Path]) -> list[Path]:
    """The agent's PATH: its own Python first, then git, then the system directories."""
    path: list[Path] = []
    for entry in (agent_scripts, git_cmd, *system):
        if entry not in path:
            path.append(entry)
    return path


def system_dirs(env: Mapping[str, str]) -> list[Path]:
    root = next((value for key, value in env.items() if key.upper() == "SYSTEMROOT"), None)
    if root:
        return [Path(root) / "System32", Path(root), Path(root) / "System32" / "Wbem"]
    return [Path("/usr/bin"), Path("/bin")]


@dataclass(frozen=True)
class GitLayout:
    git: Path
    cmd_dir: Path
    bash: Path


MSYS_ENVS = {"mingw64", "mingw32", "ucrt64", "clang64", "clangarm64"}


def git_layout(git_exe: Path) -> GitLayout:
    """Git for Windows keeps ``git.exe`` in ``<root>/cmd`` and Git Bash in ``<root>/bin``.

    Inside Git Bash, or on CI runners, ``git`` resolves to ``<root>/<mingw64|ucrt64|...>/bin``
    instead; that copy is mapped back to ``<root>/cmd``, so the agent's PATH is the same either way.
    """
    git_exe = Path(git_exe)
    if git_exe.parent.name.lower() == "bin" and git_exe.parent.parent.name.lower() in MSYS_ENVS:
        wrapper = git_exe.parent.parent.parent / "cmd" / git_exe.name
        if wrapper.exists():
            git_exe = wrapper
    bash = git_exe.parent.parent / "bin" / ("bash.exe" if os.name == "nt" else "bash")
    if not bash.exists():
        raise FileNotFoundError(f"Git Bash not found next to {git_exe}: expected {bash}")
    return GitLayout(git_exe, git_exe.parent, bash)


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pinned_version(requirements: Path, package: str) -> str | None:
    pattern = re.compile(rf"^\s*{re.escape(package)}\s*==\s*([^\s#;]+)", re.IGNORECASE)
    for line in requirements.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            return match.group(1)
    return None


_PROBE = """\
import importlib.util, json, sys, sysconfig
info = {
    "executable": sys.executable,
    "version": sys.version.split()[0],
    "pip": importlib.util.find_spec("pip") is not None,
    "guard": bool(getattr(sys.modules.get("sitecustomize"), "RP_AGENT_GUARD", False)),
    "purelib": sysconfig.get_paths()["purelib"],
}
try:
    import pytest
    info["pytest"] = pytest.__version__
except ImportError:
    info["pytest"] = None
print(json.dumps(info))
"""


def clean_python_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """``base`` (default: this process) without PYTHON* start-up hooks."""
    source = os.environ if base is None else base
    return {key: value for key, value in source.items() if not key.upper().startswith("PYTHON")}


def inspect_python(python: Path, env: Mapping[str, str] | None = None) -> dict:
    """Version, pytest, pip and guard status of ``python``, as seen by a fresh process."""
    proc = subprocess.run(
        [str(python), "-c", _PROBE],
        env=dict(clean_python_env() if env is None else env),
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return json.loads(proc.stdout)


def agent_env_problems(
    info: Mapping, *, python_version: str, pytest_version: str | None
) -> list[str]:
    problems = []
    if not str(info.get("version", "")).startswith(python_version + "."):
        problems.append(f"Python is {info.get('version')}, expected {python_version}.x")
    if pytest_version and info.get("pytest") != pytest_version:
        problems.append(f"pytest is {info.get('pytest')}, expected {pytest_version}")
    if info.get("pip"):
        problems.append("pip is installed, so the agent could install packages")
    if not info.get("guard"):
        problems.append("the network guard is not active")
    return problems


def create_agent_env(venv: Path, requirements: Path, base_python: Sequence[str]) -> dict:
    """Create ``venv`` with the pinned packages, then remove pip and install the guard."""
    if venv.exists():
        raise FileExistsError(f"{venv} exists; delete it first to rebuild it")
    subprocess.run([*base_python, "-m", "venv", str(venv)], check=True)
    python = venv_python(venv)
    pip = [str(python), "-m", "pip", "--disable-pip-version-check"]
    subprocess.run([*pip, "install", "-r", str(requirements)], check=True)
    subprocess.run([*pip, "uninstall", "--yes", "pip"], check=True)
    purelib = Path(inspect_python(python)["purelib"])
    shutil.copyfile(GUARD_DIR / "sitecustomize.py", purelib / "sitecustomize.py")
    return inspect_python(python)

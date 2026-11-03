"""Run a project's test suite once, for grading: exact outcomes, offline, hard timeout.

Output goes to a log file rather than a pipe, so a leftover child process holding the pipe
open can't hang the runner. On timeout the whole process tree is killed: ``taskkill /T`` on
Windows, the process group elsewhere.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent / "pytest_plugin"
DEFAULT_TIMEOUT_S = 60.0
NORMAL_EXIT_CODES = (0, 1)  # all passed / some failed; anything else is an infrastructure error

# Variables a Python test process needs to start and run normally. Everything else, including
# proxies, PYTEST_ADDOPTS and PYTHON* start-up hooks, stays out.
ENV_ALLOWLIST = frozenset(
    {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "OS",
        "LANG",
        "LC_ALL",
    }
)


@dataclass(frozen=True)
class SuiteRun:
    status: str  # "ok", "timeout" or "infra_error"
    exit_code: int | None
    duration_s: float
    log_path: Path
    tests: dict[str, str] = field(default_factory=dict)
    collection_errors: dict[str, str] = field(default_factory=dict)
    network_attempts: list[dict] = field(default_factory=list)
    probe_file: str | None = None
    pytest_version: str | None = None
    python_version: str | None = None
    detail: str | None = None


def suite_env(python: Path, base: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if base is None else base
    env = {key: value for key, value in source.items() if key.upper() in ENV_ALLOWLIST}
    path_key = next((key for key in env if key.upper() == "PATH"), "PATH")
    env[path_key] = os.pathsep.join([str(Path(python).parent), env.get(path_key, "")])
    env.update(
        {
            "PYTHONPATH": str(PLUGIN_DIR),
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    return env


def _process_group_options() -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


@dataclass(frozen=True)
class ProcessResult:
    timed_out: bool
    exit_code: int | None
    duration_s: float


def run_with_timeout(
    command: Sequence[str],
    *,
    cwd: Path,
    env: dict[str, str],
    log_path: Path,
    timeout_s: float,
    stdin_path: Path | None = None,
    stderr_path: Path | None = None,
) -> ProcessResult:
    """Run ``command`` with output going to ``log_path``; kill the whole tree at the timeout.

    stdin is empty unless ``stdin_path`` names a file to feed; stderr joins the log unless
    ``stderr_path`` names a file of its own.
    """
    started = time.monotonic()
    with contextlib.ExitStack() as files:
        log = files.enter_context(log_path.open("wb"))
        stdin = files.enter_context(stdin_path.open("rb")) if stdin_path else subprocess.DEVNULL
        stderr = files.enter_context(stderr_path.open("wb")) if stderr_path else subprocess.STDOUT
        proc = subprocess.Popen(
            list(command),
            cwd=cwd,
            env=env,
            stdin=stdin,
            stdout=log,
            stderr=stderr,
            **_process_group_options(),
        )
        try:
            exit_code = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            return ProcessResult(True, None, time.monotonic() - started)
    return ProcessResult(False, exit_code, time.monotonic() - started)


def run_suite(
    checkout: Path,
    python: Path,
    out_dir: Path,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    probe_module: str | None = None,
    offline: bool = True,
    extra_args: Sequence[str] = (),
    test_paths: Sequence[str] = (),
) -> SuiteRun:
    """Run pytest in ``checkout`` with the grading plugin; never raises for test failures.

    With no ``test_paths``, pytest collects the project's whole suite.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    outcomes_path = out_dir / "outcomes.json"
    log_path = out_dir / "pytest.log"
    outcomes_path.unlink(missing_ok=True)

    command = [
        str(python),
        "-m",
        "pytest",
        "-p",
        "rp_pytest",
        f"--rp-outcomes={outcomes_path}",
        "-p",
        "no:cacheprovider",
        "--continue-on-collection-errors",
        "-q",
        "--tb=short",
        "--color=no",
    ]
    if offline:
        command.append("--rp-offline")
    if probe_module:
        command.append(f"--rp-probe-module={probe_module}")
    command.extend(extra_args)
    if test_paths:
        command.extend(["--", *test_paths])

    process = run_with_timeout(
        command, cwd=checkout, env=suite_env(python), log_path=log_path, timeout_s=timeout_s
    )
    exit_code, duration = process.exit_code, process.duration_s
    if process.timed_out:
        return SuiteRun(
            status="timeout",
            exit_code=None,
            duration_s=duration,
            log_path=log_path,
            detail=f"no result after {timeout_s:g} s; the process tree was killed",
        )

    if not outcomes_path.exists():
        return SuiteRun(
            status="infra_error",
            exit_code=exit_code,
            duration_s=duration,
            log_path=log_path,
            detail=f"pytest exited with code {exit_code} and wrote no outcomes",
        )
    data = json.loads(outcomes_path.read_text(encoding="utf-8"))
    normal = exit_code in NORMAL_EXIT_CODES
    return SuiteRun(
        status="ok" if normal else "infra_error",
        exit_code=exit_code,
        duration_s=duration,
        log_path=log_path,
        tests=data["tests"],
        collection_errors=data["collection_errors"],
        network_attempts=data["network_attempts"],
        probe_file=data["probe"]["file"],
        pytest_version=data["pytest_version"],
        python_version=data["python_version"],
        detail=None if normal else f"pytest exit code {exit_code}",
    )

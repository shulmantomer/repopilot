import os
import subprocess
import sys
import time
from pathlib import Path

from repopilot_eval.testrun import PLUGIN_DIR, run_suite, run_with_timeout, suite_env

PYTHON = Path(sys.executable)


def test_run_with_timeout_can_feed_stdin_and_keep_stderr_apart(tmp_path):
    stdin = tmp_path / "in.txt"
    stdin.write_text("hello\n", encoding="utf-8")
    code = "import sys; print(sys.stdin.read().strip().upper()); print('oops', file=sys.stderr)"

    result = run_with_timeout(
        [str(PYTHON), "-c", code],
        cwd=tmp_path,
        env=dict(os.environ),
        log_path=tmp_path / "out.txt",
        timeout_s=60,
        stdin_path=stdin,
        stderr_path=tmp_path / "err.txt",
    )

    assert (result.timed_out, result.exit_code) == (False, 0)
    assert (tmp_path / "out.txt").read_text().strip() == "HELLO"
    assert (tmp_path / "err.txt").read_text().strip() == "oops"


def test_run_with_timeout_merges_stderr_and_gives_no_stdin_by_default(tmp_path):
    code = "import sys; print(repr(sys.stdin.read())); print('oops', file=sys.stderr)"

    run_with_timeout(
        [str(PYTHON), "-c", code],
        cwd=tmp_path,
        env=dict(os.environ),
        log_path=tmp_path / "log.txt",
        timeout_s=60,
    )

    log = (tmp_path / "log.txt").read_text()
    assert "''" in log and "oops" in log


def make_project(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        listing = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
        ).stdout
        return str(pid) in listing.split()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    return not (stat.exists() and stat.read_text().split()[2] == "Z")


def wait_until_dead(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.2)
    return not pid_alive(pid)


def test_test_paths_limit_the_run_to_those_files(tmp_path):
    root = make_project(
        tmp_path / "proj",
        {
            "pytest.ini": "[pytest]\n",
            "test_a.py": "def test_a():\n    pass\n",
            "test_b.py": "def test_b():\n    assert False\n",
        },
    )

    run = run_suite(root, PYTHON, tmp_path / "out", timeout_s=60, test_paths=["test_a.py"])

    assert run.tests == {"test_a.py::test_a": "passed"}


def test_pid_alive_sees_a_running_process_and_its_end():
    # Guards the tree-kill test below against passing vacuously.
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert pid_alive(proc.pid)
    finally:
        proc.kill()
        proc.wait()
    assert wait_until_dead(proc.pid, seconds=10)


def test_run_records_outcomes_and_leaves_the_checkout_clean(tmp_path):
    root = make_project(
        tmp_path / "proj", {"pytest.ini": "[pytest]\n", "test_ok.py": "def test_ok():\n    pass\n"}
    )

    run = run_suite(root, PYTHON, tmp_path / "out", timeout_s=60)

    assert run.status == "ok" and run.exit_code == 0
    assert run.tests == {"test_ok.py::test_ok": "passed"}
    assert "1 passed" in run.log_path.read_text(encoding="utf-8")
    assert not (root / ".pytest_cache").exists()
    assert not list(root.rglob("__pycache__"))


def test_a_hanging_test_is_killed_at_the_timeout(tmp_path):
    root = make_project(
        tmp_path / "proj", {"test_hang.py": "def test_hang():\n    while True:\n        pass\n"}
    )

    started = time.monotonic()
    run = run_suite(root, PYTHON, tmp_path / "out", timeout_s=3)

    assert run.status == "timeout"
    assert run.exit_code is None
    assert time.monotonic() - started < 3 + 20  # generous: interpreter start-up on slow CI runners


def test_the_whole_process_tree_is_killed_at_the_timeout(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    spawn = (
        "import os, pathlib, time; "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); "
        "time.sleep(600)"
    )
    root = make_project(
        tmp_path / "proj",
        {
            "test_spawn.py": (
                "import subprocess, sys, time\n\n"
                "def test_spawn_and_hang():\n"
                f"    subprocess.Popen([sys.executable, '-c', {spawn!r}])\n"
                "    time.sleep(600)\n"
            )
        },
    )

    started = time.monotonic()
    run = run_suite(root, PYTHON, tmp_path / "out", timeout_s=5)

    assert run.status == "timeout"
    assert time.monotonic() - started < 5 + 20
    assert pid_file.exists(), "the grandchild never started, so the test proves nothing"
    assert wait_until_dead(int(pid_file.read_text()), seconds=10)


def test_inherited_pytest_addopts_do_not_leak_into_the_run(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--definitely-not-an-option")
    root = make_project(tmp_path / "proj", {"test_ok.py": "def test_ok():\n    pass\n"})

    assert run_suite(root, PYTHON, tmp_path / "out").status == "ok"


def test_a_pytest_usage_error_is_an_infrastructure_error(tmp_path):
    root = make_project(tmp_path / "proj", {"test_ok.py": "def test_ok():\n    pass\n"})

    run = run_suite(root, PYTHON, tmp_path / "out", extra_args=["--definitely-not-an-option"])

    assert run.status == "infra_error" and run.exit_code == 4


def test_runs_are_offline_by_default(tmp_path):
    root = make_project(
        tmp_path / "proj",
        {
            "test_net.py": (
                "import socket\nimport pytest\n\n"
                "def test_dns():\n"
                "    with pytest.raises(RuntimeError):\n"
                "        socket.getaddrinfo('example.invalid', 80)\n"
            )
        },
    )

    run = run_suite(root, PYTHON, tmp_path / "out")

    assert run.tests == {"test_net.py::test_dns": "passed"}
    assert [a["call"] for a in run.network_attempts] == ["getaddrinfo"]


def test_probe_reports_the_imported_module_file(tmp_path):
    root = make_project(
        tmp_path / "proj",
        {
            "mylib.py": "X = 1\n",
            "test_lib.py": "import mylib\n\ndef test_x():\n    assert mylib.X == 1\n",
        },
    )

    run = run_suite(root, PYTHON, tmp_path / "out", probe_module="mylib")

    assert Path(run.probe_file).resolve() == (root / "mylib.py").resolve()


def test_suite_env_drops_proxies_and_pins_python_settings(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    monkeypatch.setenv("PYTHONSTARTUP", "evil.py")

    env = suite_env(PYTHON)

    assert not {key.lower() for key in env} & {"https_proxy", "pythonstartup"}
    assert env["PYTHONPATH"] == str(PLUGIN_DIR)
    assert env["PYTHONHASHSEED"] == "0" and env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PATH"].split(os.pathsep)[0] == str(PYTHON.parent)

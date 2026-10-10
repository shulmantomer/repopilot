"""The grading plugin, exercised in real pytest subprocesses (never in this test process, so
the network guard can't leak into the rest of the suite)."""

import json
from pathlib import Path

import pytest

import repopilot_eval

PLUGIN_DIR = Path(repopilot_eval.__file__).resolve().parent / "pytest_plugin"


@pytest.fixture
def run_plugin(pytester, monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONPATH", str(PLUGIN_DIR))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)

    def run(*args):
        out = tmp_path / "outcomes.json"
        pytester.runpytest_subprocess(
            "-p",
            "rp_pytest",
            f"--rp-outcomes={out}",
            "-p",
            "no:cacheprovider",
            "--continue-on-collection-errors",
            *args,
        )
        return json.loads(out.read_text(encoding="utf-8"))

    return run


def test_records_every_outcome_with_exact_node_ids(pytester, run_plugin):
    pytester.makepyfile(
        test_mix="""
        import pytest

        def test_pass():
            pass

        def test_fail():
            assert False

        def test_skip():
            pytest.skip("not here")

        @pytest.mark.xfail(reason="known bug")
        def test_xfail():
            assert False

        @pytest.mark.xfail(reason="fixed", strict=True)
        def test_xpass_strict():
            pass

        @pytest.mark.xfail(reason="fixed")
        def test_xpass():
            pass

        @pytest.fixture
        def broken_setup():
            raise RuntimeError("setup")

        def test_setup_error(broken_setup):
            pass

        @pytest.fixture
        def broken_teardown():
            yield
            raise RuntimeError("teardown")

        def test_teardown_error(broken_teardown):
            pass

        @pytest.mark.parametrize("value", [1, 2])
        def test_param(value):
            assert value == 1
        """,
        helpers='''
        def double(x):
            """
            >>> double(2)
            4
            """
            return x * 2
        ''',
        test_broken="import does_not_exist\n\ndef test_never():\n    pass\n",
    )

    data = run_plugin("--doctest-modules")
    tests = data["tests"]

    assert tests["test_mix.py::test_pass"] == "passed"
    assert tests["test_mix.py::test_fail"] == "failed"
    assert tests["test_mix.py::test_skip"] == "skipped"
    assert tests["test_mix.py::test_xfail"] == "xfailed"
    assert tests["test_mix.py::test_xpass_strict"] == "failed"
    assert tests["test_mix.py::test_xpass"] == "xpassed"
    assert tests["test_mix.py::test_setup_error"] == "error"
    assert tests["test_mix.py::test_teardown_error"] == "error"
    assert tests["test_mix.py::test_param[1]"] == "passed"
    assert tests["test_mix.py::test_param[2]"] == "failed"
    assert tests["helpers.py::helpers.double"] == "passed"
    assert "test_broken.py" in data["collection_errors"]
    assert "test_broken.py::test_never" not in tests
    assert data["exitstatus"] == 1
    assert data["pytest_version"] and data["python_version"]


def test_records_where_the_probe_module_was_imported_from(pytester, run_plugin):
    pytester.makepyfile(
        probe_target="VALUE = 1\n",
        test_probe="import probe_target\n\ndef test_it():\n    assert probe_target.VALUE == 1\n",
    )

    data = run_plugin("--rp-probe-module=probe_target")

    assert Path(data["probe"]["file"]).name == "probe_target.py"


NETWORK_TESTS = """
import socket
import urllib.request

import pytest


def test_create_connection_is_blocked():
    with pytest.raises(RuntimeError) as info:
        socket.create_connection(("203.0.113.1", 80), timeout=1)
    assert type(info.value).__name__ == "NetworkBlocked"


def test_socket_connect_is_blocked():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError):
            sock.connect(("203.0.113.1", 80))
    finally:
        sock.close()


def test_dns_is_blocked():
    with pytest.raises(RuntimeError):
        socket.getaddrinfo("example.invalid", 80)


def test_urllib_cannot_swallow_the_block():
    with pytest.raises(RuntimeError):
        urllib.request.urlopen("http://203.0.113.1/", timeout=1)


def test_pure_conversions_still_work():
    assert socket.inet_pton(socket.AF_INET6, "::1") == bytes(15) + b"\\x01"
    assert socket.inet_ntoa(bytes([127, 0, 0, 1])) == "127.0.0.1"
"""


def test_offline_mode_blocks_and_records_network_access(pytester, run_plugin):
    pytester.makepyfile(test_net=NETWORK_TESTS)

    data = run_plugin("--rp-offline")

    assert set(data["tests"].values()) == {"passed"}, data["tests"]
    assert data["offline"] is True
    attempts = data["network_attempts"]
    assert {a["call"] for a in attempts} >= {"create_connection", "socket.connect", "getaddrinfo"}
    assert any(a["nodeid"] == "test_net.py::test_dns_is_blocked" for a in attempts)


def test_offline_mode_also_blocks_network_access_at_import_time(pytester, run_plugin):
    pytester.makepyfile(
        test_import_time="import socket\nsocket.getaddrinfo('example.invalid', 80)\n"
    )

    data = run_plugin("--rp-offline")

    assert "NetworkBlocked" in data["collection_errors"]["test_import_time.py"]
    assert data["network_attempts"][0]["nodeid"] is None


def test_without_the_flag_sockets_are_untouched(pytester, run_plugin):
    pytester.makepyfile(
        test_plain=(
            "import socket\n\n"
            "def test_plain():\n"
            "    assert socket.getaddrinfo.__module__ == 'socket'\n"
        )
    )

    data = run_plugin()

    assert data["tests"] == {"test_plain.py::test_plain": "passed"}
    assert data["offline"] is False

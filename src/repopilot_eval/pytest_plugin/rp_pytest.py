"""pytest plugin loaded only when RepoPilot grades a test run.

It records the exact outcome of every test (``--rp-outcomes PATH``) and can block network
access for the whole run (``--rp-offline``). The grader loads it with ``-p rp_pytest`` and
this directory on ``PYTHONPATH``; it is never installed where agents work.

It uses the standard library only, because it runs inside the target project's environment,
and works with pytest 7.4 (netaddr's pin) as well as later versions.
"""

from __future__ import annotations

import json
import os
import platform
import socket
import sys

import pytest


class NetworkBlocked(RuntimeError):
    """Code under test tried to use the network during a graded run.

    A RuntimeError rather than an OSError, so code that handles connection errors (urllib,
    retry loops) can't swallow it and quietly carry on.
    """


_SOCKET_METHODS = ("connect", "connect_ex", "sendto")
_SOCKET_FUNCTIONS = (
    "create_connection",
    "getaddrinfo",
    "gethostbyname",
    "gethostbyname_ex",
    "gethostbyaddr",
)

_state = {"current": None, "offline": False, "attempts": [], "tests": {}, "collection_errors": {}}


def _block(call, args):
    target = repr(args[-1]) if args else ""
    _state["attempts"].append({"nodeid": _state["current"], "call": call, "target": target})
    raise NetworkBlocked(f"network access is disabled during graded test runs: {call}({target})")


def _function_guard(name):
    def guard(*args, **kwargs):
        _block(name, args)

    guard.__name__ = guard.__qualname__ = name
    return guard


def _method_guard(name):
    def guard(self, *args, **kwargs):
        _block(f"socket.{name}", args)

    guard.__name__ = guard.__qualname__ = name
    return guard


def install_network_guard():
    """Replace the socket entry points that reach the network; pure helpers keep working."""
    if _state["offline"]:
        return
    for name in _SOCKET_METHODS:
        setattr(socket.socket, name, _method_guard(name))
    for name in _SOCKET_FUNCTIONS:
        setattr(socket, name, _function_guard(name))
    _state["offline"] = True


def pytest_addoption(parser):
    group = parser.getgroup("rp_pytest", "RepoPilot grading")
    group.addoption(
        "--rp-outcomes",
        default=None,
        metavar="PATH",
        help="write every test outcome to PATH as JSON",
    )
    group.addoption(
        "--rp-offline",
        action="store_true",
        default=False,
        help="block network access for the whole run",
    )
    group.addoption(
        "--rp-probe-module",
        default=None,
        metavar="NAME",
        help="record where module NAME was imported from",
    )


def pytest_configure(config):
    # Runs before collection, so imports of the code under test are covered too.
    if config.getoption("rp_offline"):
        install_network_guard()


def pytest_collectreport(report):
    if report.failed:
        lines = [line for line in report.longreprtext.splitlines() if line.strip()]
        _state["collection_errors"][report.nodeid or "<session>"] = lines[-1][:500] if lines else ""


def pytest_runtest_logstart(nodeid, location):
    _state["current"] = nodeid


def pytest_runtest_logfinish(nodeid, location):
    _state["current"] = None


def pytest_runtest_logreport(report):
    tests = _state["tests"]
    expected_failure = hasattr(report, "wasxfail")
    if report.when == "setup":
        if report.failed:
            tests[report.nodeid] = "error"
        elif report.skipped:
            tests[report.nodeid] = "xfailed" if expected_failure else "skipped"
    elif report.when == "call":
        if report.passed:
            tests[report.nodeid] = "xpassed" if expected_failure else "passed"
        elif report.failed:
            tests[report.nodeid] = "failed"  # includes strict XPASS
        else:
            tests[report.nodeid] = "xfailed" if expected_failure else "skipped"
    elif report.failed:  # teardown
        tests[report.nodeid] = "error"


def pytest_sessionfinish(session, exitstatus):
    path = session.config.getoption("rp_outcomes")
    if not path:
        return
    probe_name = session.config.getoption("rp_probe_module")
    probe = sys.modules.get(probe_name) if probe_name else None
    data = {
        "schema": 1,
        "exitstatus": int(exitstatus),
        "pytest_version": pytest.__version__,
        "python_version": platform.python_version(),
        "platform": sys.platform,
        "offline": _state["offline"],
        "probe": {"module": probe_name, "file": getattr(probe, "__file__", None)},
        "collection_errors": dict(sorted(_state["collection_errors"].items())),
        "network_attempts": _state["attempts"],
        "tests": dict(sorted(_state["tests"].items())),
    }
    temporary = f"{path}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(temporary, path)

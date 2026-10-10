"""Network guard for the eval agent's Python (``.venv-agent``), installed as ``sitecustomize``.

Every Python process the agent starts from ``.venv-agent`` imports this module at start-up. It
blocks socket connections and DNS lookups and appends each attempt to the file named by
``RP_NETWORK_LOG``, so the run's audit can report it (PROTOCOL.md, section 6).

It mirrors the grader's guard in ``pytest_plugin/rp_pytest.py``, which stays separate because
the grader is frozen with ``tasks-v1``. Standard library only: it runs in the agent's
environment. A process started with ``python -S`` skips it, so it is a safety net for honest
mistakes, not a sandbox.
"""

import json
import os
import socket
import sys
import time

RP_AGENT_GUARD = True


class NetworkBlocked(RuntimeError):
    """The agent's code tried to use the network.

    A RuntimeError rather than an OSError, so code that handles connection errors (urllib,
    pip, retry loops) can't swallow it and quietly carry on.
    """


_SOCKET_METHODS = ("connect", "connect_ex", "sendto")
_SOCKET_FUNCTIONS = (
    "create_connection",
    "getaddrinfo",
    "gethostbyname",
    "gethostbyname_ex",
    "gethostbyaddr",
)


def _record(call, target):
    path = os.environ.get("RP_NETWORK_LOG")
    if not path:
        return
    entry = {"time": time.time(), "pid": os.getpid(), "call": call, "target": target}
    entry["argv"] = list(getattr(sys, "argv", []))
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # the block itself still happens


def _block(call, args):
    target = repr(args[0]) if args else ""
    _record(call, target)
    raise NetworkBlocked(f"network access is disabled for the agent: {call}({target})")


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


def _install():
    for name in _SOCKET_METHODS:
        setattr(socket.socket, name, _method_guard(name))
    for name in _SOCKET_FUNCTIONS:
        setattr(socket, name, _function_guard(name))


_install()

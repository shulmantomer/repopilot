"""Run fixed tool calls through the kit's real server, for the kit-v1 / kit-v1.1 equivalence check.

The index is built with ``python -m repopilot index`` and served with ``python -m repopilot
serve``, exactly as an eval run does, so the outputs and timings are the server's own. Each
call's output and its wall time are recorded; ``ready_s`` is the first search, which waits for
the engine to load.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import yaml

CALLS_FILE = Path("eval") / "kit-equivalence" / "calls.yaml"


def load_calls(path: Path, repo: str) -> list[tuple[str, dict]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if repo not in data:
        raise ValueError(f"{path} has no calls for {repo}")
    return [(tool, arguments) for tool, arguments in data[repo]]


class _Client:
    def __init__(self, command: list[str], cwd: Path) -> None:
        self.proc = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.next_id = 0

    def request(self, method: str, params: dict) -> dict:
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"the server exited during {method}")
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                return reply

    def notify(self, method: str) -> None:
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(timeout=60)


def run_calls(python: Path, ws: Path, index_dir: Path, calls: list[tuple[str, dict]]) -> dict:
    """Index ``ws``, start the server on it, make ``calls`` in order, and time everything."""
    started = time.perf_counter()
    subprocess.run(
        [str(python), "-m", "repopilot", "index", "--root", str(ws), "--out", str(index_dir)],
        check=True,
        capture_output=True,
    )
    index_s = time.perf_counter() - started
    serve = [str(python), "-m", "repopilot", "serve", "--root", str(ws), "--index", str(index_dir)]
    client = _Client(serve, ws)
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "kit-equivalence", "version": "1"},
            },
        )
        client.notify("notifications/initialized")
        results = []
        for tool, arguments in calls:
            started = time.perf_counter()
            reply = client.request("tools/call", {"name": tool, "arguments": arguments})
            seconds = time.perf_counter() - started
            result = reply.get("result", {})
            text = "".join(part.get("text", "") for part in result.get("content", []))
            results.append(
                {
                    "tool": tool,
                    "arguments": arguments,
                    "is_error": bool(result.get("isError")) or "error" in reply,
                    "seconds": round(seconds, 3),
                    "output": text if "error" not in reply else json.dumps(reply["error"]),
                }
            )
    finally:
        client.close()
    return {"index_s": round(index_s, 2), "calls": results}


def differences(old: dict, new: dict) -> list[str]:
    """Calls whose output differs between two recorded runs (timings are ignored)."""
    found = []
    for a, b in zip(old["calls"], new["calls"], strict=True):
        if (a["tool"], a["arguments"]) != (b["tool"], b["arguments"]):
            raise ValueError("the two runs made different calls")
        if a["output"] != b["output"] or a["is_error"] != b["is_error"]:
            found.append(f"{a['tool']} {json.dumps(a['arguments'])}")
    return found

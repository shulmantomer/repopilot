"""The kit end to end: `python -m repopilot` builds, searches and serves over real stdio."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from repopilot.cli import engine_loader
from repopilot.index.store import build_index, save_index
from repopilot_eval.gitenv import git

CITATION = re.compile(r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.?\w*):(\d+)(?:-(\d+))?(?![\w:])")
COMMIT = re.compile(r"\bcommit ([0-9a-f]{10})\b")


@pytest.fixture
def clone(calc, tmp_path) -> Path:
    path = tmp_path / "clone"
    git(["clone", "--quiet", str(calc.path), str(path)])
    return path


def repopilot(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "repopilot", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def unresolved_citations(root: Path, text: str) -> list[str]:
    """Every path:line or path:start-end citation that doesn't point inside an existing file."""
    bad = []
    for path, start, end in CITATION.findall(text):
        file = root / path
        if not file.is_file():
            bad.append(f"{path}:{start} (no such file)")
            continue
        count = len(file.read_text(encoding="utf-8").splitlines())
        if not 1 <= int(start) <= int(end or start) <= count:
            bad.append(f"{path}:{start}-{end} (the file has {count} lines)")
    for sha in COMMIT.findall(text):
        found = subprocess.run(
            ["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=root, capture_output=True
        )
        if found.returncode != 0:
            bad.append(f"commit {sha}")
    return bad


def test_the_citation_check_catches_bad_citations(clone):
    assert unresolved_citations(clone, "calc/__init__.py:1-3 README:1") == []
    assert unresolved_citations(clone, "calc/missing.py:1 calc/__init__.py:900") != []
    assert unresolved_citations(clone, "commit 0123456789") == ["commit 0123456789"]


def test_a_dense_mode_without_vectors_falls_back_to_bm25(clone, capsys):
    engine = engine_loader(clone, None, "hybrid", None)()

    assert engine.config.mode == "bm25"
    assert "falls back to bm25" in capsys.readouterr().err


def test_an_index_of_another_commit_still_loads_with_a_warning(calc, clone, tmp_path, capsys):
    save_index(build_index(clone), tmp_path / "index")
    git(["checkout", "--quiet", "--detach", calc.base], cwd=clone)

    engine = engine_loader(clone, tmp_path / "index", "bm25", None)()

    assert engine.index.head == calc.later
    assert f"but HEAD is {calc.base[:12]}" in capsys.readouterr().err


def test_index_builds_and_saves_an_index(clone, tmp_path):
    result = repopilot("index", "--root", str(clone), "--out", str(tmp_path / "index"), cwd=clone)

    assert result.returncode == 0, result.stderr
    manifest = json.loads((tmp_path / "index" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["commit"] == 4
    assert "chunks" in result.stdout and manifest["head"][:12] in result.stdout


def test_search_prints_cited_hits(clone):
    result = repopilot("search", "keep a value between bounds", "--root", str(clone), cwd=clone)

    assert result.returncode == 0, result.stderr
    assert "calc/__init__.py:" in result.stdout
    assert unresolved_citations(clone, result.stdout) == []


class StdioClient:
    def __init__(self, process: subprocess.Popen) -> None:
        self.process = process
        self.next_id = 1

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict | None = None) -> dict:
        message_id, self.next_id = self.next_id, self.next_id + 1
        self.send({"jsonrpc": "2.0", "id": message_id, "method": method, "params": params or {}})
        reply = json.loads(self.process.stdout.readline())
        assert reply["id"] == message_id
        return reply

    def call(self, name: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is False, result
        return result["content"][0]["text"]


@pytest.fixture
def server(clone, tmp_path):
    process = subprocess.Popen(
        [sys.executable, "-m", "repopilot", "serve", "--root", str(clone)],
        cwd=tmp_path,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env={**os.environ, "REPOPILOT_MCP_LOG": str(tmp_path / "mcp.jsonl")},
    )
    yield StdioClient(process)
    process.stdin.close()
    process.wait(timeout=30)
    process.stdout.close()
    process.stderr.close()


def test_the_server_answers_every_tool_with_citations_that_resolve(server, clone, tmp_path):
    hello = server.request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}})
    server.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    tools = server.request("tools/list")["result"]["tools"]

    assert hello["result"]["protocolVersion"] == "2025-11-25"
    assert [tool["name"] for tool in tools] == [
        "search",
        "find_symbol",
        "related_tests",
        "get_conventions",
    ]
    outputs = {
        "search": server.call("search", {"query": "keep a value between bounds"}),
        "commits": server.call("search", {"query": "fix clamp", "kinds": ["commit"]}),
        "find_symbol": server.call("find_symbol", {"name": "clamp"}),
        "related_tests": server.call("related_tests", {"target": "calc/__init__.py"}),
        "get_conventions": server.call("get_conventions", {}),
    }
    assert "calc/__init__.py:13-14" in outputs["find_symbol"]
    assert "commit " in outputs["commits"]
    assert "--doctest-modules" in outputs["get_conventions"]
    for name, text in outputs.items():
        assert unresolved_citations(clone, text) == [], name

    log = [json.loads(line) for line in (tmp_path / "mcp.jsonl").read_text().splitlines()]
    assert log[0]["method"] == "initialize" and log[0]["requested"] == "2025-11-25"
    assert [entry.get("tool") for entry in log if entry["method"] == "tools/call"] == [
        "search",
        "search",
        "find_symbol",
        "related_tests",
        "get_conventions",
    ]


def test_without_a_root_the_server_serves_the_repository_it_was_started_in(clone):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    process = subprocess.Popen(
        [sys.executable, "-m", "repopilot", "serve"],
        cwd=clone / "calc" / "tests",  # a subfolder: the root is the repository's top level
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )
    client = StdioClient(process)
    try:
        client.request("initialize", {"protocolVersion": "2025-11-25"})
        text = client.call("find_symbol", {"name": "clamp"})
    finally:
        process.stdin.close()
        process.wait(timeout=30)
        process.stdout.close()
        process.stderr.close()

    assert "calc/__init__.py:13-14" in text


def test_the_related_tests_command_runs(server, clone):
    text = server.call("related_tests", {"target": "calc/__init__.py"})
    command = next(line for line in text.splitlines() if line.startswith("python -m pytest "))

    result = subprocess.run(
        [sys.executable, *command.split()[1:], "-p", "no:cacheprovider", "-q"],
        cwd=clone,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 0, result.stdout
    assert "4 passed" in result.stdout  # three tests and the module's doctest

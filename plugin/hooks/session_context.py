"""SessionStart hook: tells Claude, in a few lines, what RepoPilot offers in this repository.

Claude Code adds this hook's stdout to Claude's context. The test command line needs the
repopilot package; without it, that line is left out.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

LINES = (
    "RepoPilot is set up for this repository.",
    "- The repo-knowledge tools answer questions about its code, tests, docs and history, with "
    "citations: search, find_symbol, related_tests and get_conventions. Use them to find code "
    "and its tests before reading files.",
    "- To fix a bug, an issue or a failing test, follow the repopilot:fix-issue skill.",
)


def test_command(root: Path) -> str:
    try:
        from repopilot.conventions import pytest_config
    except ImportError:
        return ""
    config = pytest_config(root)
    return f"- The tests run with: python -m pytest (configured in {config[0]})." if config else ""


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        data = {}
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    lines = list(LINES)
    try:
        command = test_command(root)
    except Exception:  # the context is a hint; never fail the session over it
        command = ""
    if command:
        lines.append(command)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""What the kit arm adds to a run: the plugin, the prebuilt index, and the MCP config (ADR-005).

The index is built before the session, outside the workspace, so it doesn't count toward a
run's time limit. The plugin's own ``.mcp.json`` doesn't load under ``--strict-mcp-config``, so
the server comes through ``--mcp-config``, with ``alwaysLoad`` on the server (ADR-014).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

PLUGIN_DIR = Path("plugin")
SERVER = "repo-knowledge"


def build_kit_index(python: Path, ws: Path, out: Path, timeout_s: float = 600) -> str:
    """Index ``ws`` into ``out`` with ``python -m repopilot index``; its summary line."""
    command = [str(python), "-m", "repopilot", "index", "--root", str(ws), "--out", str(out)]
    build = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s)
    if build.returncode != 0:
        raise RuntimeError(f"building the kit's index failed: {build.stderr.strip()}")
    return build.stdout.strip()


def write_mcp_config(path: Path, *, python: Path, ws: Path, index: Path, log: Path) -> Path:
    args = ["-m", "repopilot", "serve", "--root", str(ws), "--index", str(index)]
    server = {
        "type": "stdio",
        "command": str(python),
        "args": [*args, "--log", str(log)],
        "alwaysLoad": True,
    }
    path.write_text(json.dumps({"mcpServers": {SERVER: server}}, indent=2), encoding="utf-8")
    return path

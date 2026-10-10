"""A minimal MCP server over stdio for the isolation smoke test. Standard library only.

Its one tool, ``hello``, answers with a word naming the route the server was started through:
``--route plugin`` from the plugin's ``.mcp.json``, ``--route flag`` from ``--mcp-config``. The
smoke test can then tell which route Claude Code connected under ``--strict-mcp-config``.
Messages are newline-delimited JSON-RPC 2.0, as the MCP stdio transport specifies.
"""

import argparse
import json
import sys

TOOL = {
    "name": "hello",
    "description": "Returns the RepoPilot smoke-test word for this server's route.",
    "inputSchema": {"type": "object", "properties": {}},
}


def handle(message: dict, route: str) -> dict | None:
    method, message_id = message.get("method"), message.get("id")
    if message_id is None:
        return None  # a notification
    params = message.get("params") or {}
    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "rp-hello", "version": "0.1.0"},
        }
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call" and params.get("name") == "hello":
        text = f"RP-HELLO-MCP-{route.upper()}"
        result = {"content": [{"type": "text", "text": text}], "isError": False}
    elif method == "ping":
        result = {}
    else:
        error = {"code": -32601, "message": f"unknown method or tool: {method}"}
        return {"jsonrpc": "2.0", "id": message_id, "error": error}
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--route", default="plugin")
    route = parser.parse_args().route
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = handle(message, route) if isinstance(message, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())

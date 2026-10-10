"""The repo-knowledge MCP server's protocol: newline-delimited JSON-RPC 2.0 over stdio.

Standard library only. It speaks the handshake-based protocol revisions, 2024-11-05 to
2025-11-25. A client that also speaks the 2026-07-28 revision probes with ``server/discover``
first; the "method not found" answer makes it fall back to ``initialize``.

The tools themselves live in a toolbox (``repopilot.tools``): ``instructions``, ``definitions()``
and ``call(name, arguments)``, which returns text or raises ``ToolError``.
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from typing import TextIO

from repopilot import __version__

SERVER_NAME = "repo-knowledge"
SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # newest first

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


class ToolError(Exception):
    """A failed call Claude can act on, such as a bad argument. Reported in the tool's result."""


def _error(message_id, code: int, text: str) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": text}}


class Server:
    def __init__(self, tools, log: Callable[[dict], None] | None = None) -> None:
        self.tools = tools
        self.log = log

    def _record(self, entry: dict) -> None:
        if self.log is not None:
            self.log({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry})

    def handle(self, message: dict) -> dict | None:
        """The reply to one message, or None for a notification or a response."""
        message_id = message.get("id")
        if "method" not in message:
            if "result" in message or "error" in message:
                return None  # a response; this server sends no requests
            return _error(message_id, INVALID_REQUEST, "a request needs a method")
        if message_id is None:
            return None  # a notification
        method = message["method"]
        params = message.get("params") or {}
        started = time.perf_counter()
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
            result = {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": self.tools.instructions,
            }
            self._record(
                {
                    "method": method,
                    "requested": requested,
                    "answered": version,
                    "client": params.get("clientInfo"),
                }
            )
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [self._listed(tool) for tool in self.tools.definitions()]}
            self._record({"method": method})
        elif method == "tools/call":
            return self._call(message_id, params, started)
        else:
            self._record({"method": method, "error": "method not found"})
            return _error(message_id, METHOD_NOT_FOUND, f"method not found: {method}")
        return {"jsonrpc": "2.0", "id": message_id, "result": result}

    @staticmethod
    def _listed(tool: dict) -> dict:
        annotations = {"readOnlyHint": True, "openWorldHint": False, **tool.get("annotations", {})}
        meta = {"anthropic/alwaysLoad": True, **tool.get("_meta", {})}
        return {**tool, "annotations": annotations, "_meta": meta}

    def _call(self, message_id, params: dict, started: float) -> dict:
        name, arguments = params.get("name"), params.get("arguments") or {}
        names = {tool["name"] for tool in self.tools.definitions()}
        if name not in names:
            return _error(message_id, INVALID_PARAMS, f"unknown tool: {name}")
        if not isinstance(arguments, dict):
            return _error(message_id, INVALID_PARAMS, "arguments must be an object")
        try:
            text, is_error = self.tools.call(name, arguments), False
        except ToolError as exc:
            text, is_error = str(exc), True
        except Exception as exc:  # a bug in a tool must not take the server down
            text, is_error = f"{name} failed: {type(exc).__name__}: {exc}", True
            print(f"repo-knowledge: {text}", file=sys.stderr)
        self._record(
            {
                "method": "tools/call",
                "tool": name,
                "arguments": arguments,
                "is_error": is_error,
                "chars": len(text),
                "ms": round((time.perf_counter() - started) * 1000),
            }
        )
        content = [{"type": "text", "text": text}]
        return {
            "jsonrpc": "2.0",
            "id": message_id,
            "result": {"content": content, "isError": is_error},
        }


def serve(server: Server, stdin: TextIO, stdout: TextIO) -> None:
    """Answer each line of ``stdin`` on ``stdout`` until the input closes."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply = _error(None, PARSE_ERROR, "parse error")
        else:
            if isinstance(message, dict):
                reply = server.handle(message)
            else:
                reply = _error(None, INVALID_REQUEST, "expected a JSON object")
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()

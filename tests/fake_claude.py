"""A stand-in for the `claude` CLI in runner tests: no model, a scripted session.

It prints a version for `--version`. Otherwise it reads the prompt from stdin, fixes the calc
fixture's bug on disk the way an agent would, and writes a stream-json transcript:
partial-message events, tool calls with results, and a result event. With `--mcp-config` it
also "calls" a kit tool. It leaves a root `.coverage` file behind, as pytest-cov does.
"""

import json
import sys
from pathlib import Path

VERSION = "2.1.283 (Claude Code)"
BUG = "return max(low, value)"
FIX = "return max(low, min(value, high))"


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def request(message_id: str, blocks: list[dict], output_tokens: int) -> None:
    usage = {
        "input_tokens": 10,
        "output_tokens": 2,
        "cache_read_input_tokens": 1000,
        "cache_creation_input_tokens": 200,
        "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 200},
        "service_tier": "standard",
        "inference_geo": "global",
    }
    message = {"id": message_id, "model": "claude-haiku-5-5", "usage": usage}
    emit({"type": "stream_event", "event": {"type": "message_start", "message": message}})
    for block in blocks:
        emit({"type": "assistant", "message": {**message, "content": [block]}})
    final = {"type": "message_delta", "usage": {"output_tokens": output_tokens}}
    emit({"type": "stream_event", "event": final})
    emit({"type": "stream_event", "event": {"type": "message_stop"}})


def result(call_id: str, text: str) -> None:
    block = {"type": "tool_result", "tool_use_id": call_id, "content": text, "is_error": False}
    emit({"type": "user", "message": {"content": [block]}})


def main() -> int:
    if "--version" in sys.argv:
        print(VERSION)
        return 0
    prompt = sys.stdin.read()
    assert "<issue>" in prompt, prompt
    kit = "--mcp-config" in sys.argv
    emit({"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "tools": ["Read"]})
    source = Path("calc") / "__init__.py"
    blocks = [{"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": str(source)}}]
    if kit:
        search = {"query": "clamp"}
        blocks.append(
            {"type": "tool_use", "id": "k1", "name": "mcp__repo-knowledge__search", "input": search}
        )
    request("m1", blocks, output_tokens=50)
    text = source.read_bytes().decode("utf-8")
    result("r1", text)
    if kit:
        result("k1", "1. calc/__init__.py:13-14  [code] clamp")
    source.write_bytes(text.replace(BUG, FIX).encode("utf-8"))  # line endings as they were
    edit = {"file_path": str(source.resolve()), "old_string": BUG, "new_string": FIX}
    request("m2", [{"type": "tool_use", "id": "e1", "name": "Edit", "input": edit}], 30)
    result("e1", "The file has been updated.")
    Path(".coverage").write_bytes(b"SQLite format 3\x00")
    request("m3", [{"type": "text", "text": "Fixed clamp."}], output_tokens=20)
    model_usage = {"claude-haiku-5-5": {"outputTokens": 100, "costBasis": "unknown"}}
    emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "num_turns": 3,
            "total_cost_usd": 0.5,
            "modelUsage": model_usage,
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

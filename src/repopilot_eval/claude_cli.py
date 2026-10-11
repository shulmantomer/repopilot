"""Run Claude Code headless (``claude -p``) the way both eval arms run it, and read its output.

The command line, settings and output parsing live here, so the Block 4 smoke test and the
Phase 3 eval runner share them (ADR-005). Output is stream-json: one JSON event per line. Only
part of its format is documented, so the parser keeps whatever it doesn't recognise out of the
way instead of failing on it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from repopilot_eval.agentenv import RECIPE_EFFORT
from repopilot_eval.testrun import ProcessResult, run_with_timeout

HOOK_SCRIPT = Path(__file__).resolve().with_name("hook_log.py")
LOGGED_HOOK_EVENTS = ("InstructionsLoaded", "SessionStart", "PreToolUse")

# The same tools in both arms. Left out: network tools, the second shell, and tools that need
# a person, claude.ai or a desktop (ADR-005).
AGENT_TOOLS = (
    "Bash",
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "Agent",
    "Skill",
    "ToolSearch",
    "TaskCreate",
    "TaskGet",
    "TaskList",
    "TaskUpdate",
    "TaskOutput",
    "TaskStop",
)
# Edit rules govern every file-writing tool; Write(path) rules are never consulted.
ALLOW_RULES = (
    "Skill",
    "Edit(./**)",
    "Bash(python *)",
    "Bash(pytest *)",
    "Bash(git diff *)",
    "Bash(git status *)",
    "Bash(git log *)",
    "Bash(git show *)",
)
DENY_RULES = ("Bash(pip *)", "Bash(curl *)", "Bash(wget *)")
VARIANTS = ("restricted", "setting-sources")


def logging_hooks(python: Path, log: Path) -> dict:
    handler = {
        "type": "command",
        "command": str(python),
        "args": ["-I", str(HOOK_SCRIPT), str(log)],
    }
    hooks = {}
    for event in LOGGED_HOOK_EVENTS:
        entry: dict = {"hooks": [dict(handler)]}
        if event == "PreToolUse":
            entry = {"matcher": "*", **entry}
        hooks[event] = [entry]
    return hooks


def build_settings(
    *,
    recipe: bool,
    hook_python: Path,
    hook_log: Path,
    block_reads: bool = False,
    mcp_servers: Sequence[str] = (),
) -> dict:
    """The ``--settings`` JSON: logging hooks always; the recipe's permissions when ``recipe``.

    ``mcp_servers`` are the kit's MCP servers. In dontAsk mode their tools need an allow rule,
    and both arms get it, so the arms' settings stay identical.

    ``block_reads`` turns on ``permissions.blockReadsOutsideWorkingDirectories``. It also makes
    commands the shell parser can't trace prompt, and in dontAsk mode the first smoke session
    lost every ``python -c "..."`` to it, so it is off unless asked for.
    """
    settings: dict = {"hooks": logging_hooks(hook_python, hook_log)}
    if recipe:
        allow = [*ALLOW_RULES, *(f"mcp__{name}" for name in mcp_servers)]
        settings["permissions"] = {"allow": allow, "deny": list(DENY_RULES)}
        if block_reads:
            settings["permissions"]["blockReadsOutsideWorkingDirectories"] = True
        settings["disableClaudeAiConnectors"] = True
        settings["syncClaudeAiPlugins"] = False
    return settings


@dataclass(frozen=True)
class RunOptions:
    model: str
    max_turns: int
    recipe: bool = True
    variant: str = "restricted"
    plugin_dir: Path | None = None
    mcp_config: Path | None = None
    budget_usd: float | None = None
    # Eval runs: the main session's message_delta events carry each request's final usage.
    partial_messages: bool = False
    # False only to test a plugin's own .mcp.json route, which --strict-mcp-config hides.
    strict_mcp: bool = True

    def __post_init__(self) -> None:
        if self.variant not in VARIANTS:
            raise ValueError(f"unknown variant {self.variant!r}; expected one of {VARIANTS}")


def build_command(claude: Path, settings: Path, options: RunOptions) -> list[str]:
    command = [
        str(claude),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        *(["--include-partial-messages"] if options.partial_messages else []),
        "--model",
        options.model,
        "--max-turns",
        str(options.max_turns),
        "--settings",
        str(settings),
    ]
    if options.budget_usd is not None:
        command += ["--max-budget-usd", f"{options.budget_usd:.2f}"]
    if options.recipe:
        command += [
            "--effort",
            RECIPE_EFFORT,
            "--permission-mode",
            "dontAsk",
            "--permission-prompts",
            "none",
            *(["--strict-mcp-config"] if options.strict_mcp else []),
            "--no-session-persistence",
            "--tools",
            ",".join(AGENT_TOOLS),
        ]
        if options.variant == "restricted":
            command.append("--restricted")
        else:
            command += ["--setting-sources", "project,local"]
    if options.plugin_dir is not None:
        command += ["--plugin-dir", str(options.plugin_dir)]
    if options.mcp_config is not None:
        command += ["--mcp-config", str(options.mcp_config)]
    return command


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict
    parent: str | None = None
    output: str | None = None
    is_error: bool = False
    denied: bool = False


@dataclass
class Transcript:
    init: dict | None = None
    calls: list[ToolCall] = field(default_factory=list)
    result: dict | None = None
    denials: list = field(default_factory=list)
    hook_events: list[dict] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    bad_lines: int = 0

    @property
    def final_text(self) -> str:
        if self.result and isinstance(self.result.get("result"), str):
            return self.result["result"]
        return self.texts[-1] if self.texts else ""


# How a denied call reads in its tool result when no denial record names it.
_DENIAL_TEXT = re.compile(r"permission|denied", re.IGNORECASE)


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text_of(part) for part in content)
    if isinstance(content, dict):
        return str(content.get("text", ""))
    return ""


def parse_stream(lines: Iterable[str]) -> Transcript:
    transcript = Transcript()
    calls: dict[str, ToolCall] = {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            transcript.bad_lines += 1
            continue
        if not isinstance(event, dict):
            transcript.bad_lines += 1
            continue
        kind, subtype = event.get("type"), str(event.get("subtype") or "")
        if kind == "system":
            if subtype == "init" and transcript.init is None:
                transcript.init = event
            elif "permission" in subtype:
                transcript.denials.append(event)
            elif subtype.startswith("hook"):
                transcript.hook_events.append(event)
        elif kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    call = ToolCall(
                        str(block.get("id", "")),
                        str(block.get("name", "")),
                        block.get("input") or {},
                        event.get("parent_tool_use_id"),
                    )
                    transcript.calls.append(call)
                    calls[call.id] = call
                elif block.get("type") == "text":
                    transcript.texts.append(str(block.get("text", "")))
        elif kind == "user":
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    call = calls.get(str(block.get("tool_use_id")))
                    if call is not None:
                        call.output = _text_of(block.get("content"))
                        call.is_error = bool(block.get("is_error"))
        elif kind == "result":
            transcript.result = event
            transcript.denials.extend(event.get("permission_denials") or [])
    denied_ids = {str(d.get("tool_use_id")) for d in transcript.denials if isinstance(d, dict)}
    for call in transcript.calls:
        by_text = call.is_error and bool(_DENIAL_TEXT.search(call.output or ""))
        call.denied = call.id in denied_ids or by_text
    return transcript


def read_jsonl(path: Path) -> list[dict]:
    """The JSON objects in a JSON-lines file; a missing file or a bad line gives nothing."""
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            entries.append(value)
    return entries


@dataclass(frozen=True)
class ClaudeRun:
    process: ProcessResult
    stream_path: Path
    stderr_path: Path
    transcript: Transcript


def run_claude(
    command: Sequence[str],
    *,
    cwd: Path,
    env: dict[str, str],
    prompt: str,
    out_dir: Path,
    timeout_s: float,
) -> ClaudeRun:
    """Run one session: the prompt on stdin, stdout (stream-json) and stderr kept apart."""
    out_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = out_dir / "prompt.txt"
    prompt_path.write_bytes(prompt.encode("utf-8"))
    stream, stderr = out_dir / "stream.jsonl", out_dir / "stderr.txt"
    process = run_with_timeout(
        command,
        cwd=cwd,
        env=env,
        log_path=stream,
        timeout_s=timeout_s,
        stdin_path=prompt_path,
        stderr_path=stderr,
    )
    lines = stream.read_text(encoding="utf-8", errors="replace").splitlines()
    return ClaudeRun(process, stream, stderr, parse_stream(lines))

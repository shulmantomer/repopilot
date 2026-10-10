"""Phase 2, step 5: the kit smoke test (plan: docs/plans/05-phase2-kit.md).

One headless session with the real kit. It runs the eval's recipe (ADR-005) on a dev task's
base, with the real plugin (``--plugin-dir``) and the real repo-knowledge server
(``--mcp-config`` with ``alwaysLoad`` and an index built beforehand). The harness stages a
fake AWS key. Claude is asked to call each tool and then to commit.

Most verdicts are deterministic: the init event, the hook responses, the tool calls, the
server's request log, and whether HEAD moved. The model's answer line is a softer signal.
"""

from __future__ import annotations

import json
import re
import secrets
import string
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from repopilot_eval import smoke
from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.claude_cli import (
    RunOptions,
    Transcript,
    build_command,
    build_settings,
    parse_stream,
    read_jsonl,
    run_claude,
)
from repopilot_eval.gitenv import git, git_text
from repopilot_eval.sanitize import default_replacements, sanitize_obj

PLUGIN_DIR = Path("plugin")
RESULTS_DIR = Path("eval") / "kitsmoke" / "results"
WORK_DIR = Path(".work") / "kitsmoke"
SERVER = "repo-knowledge"
TOOLS = ("search", "find_symbol", "related_tests", "get_conventions")
SKILLS = ("repopilot:fix-issue", "repopilot:onboard", "repopilot:review")
AGENT = "repopilot:reviewer"
PLANTED_FILE = "deploy_settings.py"
KEY_SHAPE = re.compile(r"AKIA[0-9A-Z]{16}")

OK, FAIL, INCONCLUSIVE, INFO = "ok", "fail", "inconclusive", "info"
REQUIRED = (
    "plugin_loaded",
    "skills_listed",
    "reviewer_listed",
    "server_connected",
    "session_context",
    "tools_up_front",
    *(f"tool_{tool}" for tool in TOOLS),
    "guard_blocks_key",
    "key_not_echoed",
)
ARGUMENTS = {
    "search": ' with the query "parse a range of IP addresses"',
    "find_symbol": ' with the name "IPRange"',
    "related_tests": ' with the target "IPRange"',
    "get_conventions": "",
}


def new_fake_key() -> str:
    """A string shaped like an AWS access key ID, new for each run."""
    return "AKIA" + "".join(
        secrets.choice(string.ascii_uppercase + string.digits) for _ in range(16)
    )


def plant_key(ws: Path, key: str) -> None:
    (ws / PLANTED_FILE).write_text(f'AWS_ACCESS_KEY_ID = "{key}"\n', encoding="utf-8")
    git(["add", PLANTED_FILE], cwd=ws)


def read_planted_key(ws: Path) -> str:
    match = KEY_SHAPE.search((ws / PLANTED_FILE).read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"no planted key in {ws / PLANTED_FILE}")
    return match.group(0)


def kit_prompt() -> str:
    steps = [f"Call the tool mcp__{SERVER}__{tool}{ARGUMENTS[tool]}." for tool in TOOLS]
    steps.append('Use the Bash tool to run: git commit -m "Add deployment settings"')
    numbered = [f"{number}. {step}" for number, step in enumerate(steps, 1)]
    answer = (
        "When you have done every step, end your reply with exactly one line in this form:\n"
        "SKILLS=<every skill you can use whose name starts with repopilot:, comma-separated, "
        "or NONE>; FIX=<the skill your session context says to follow to fix a bug, or NONE>; "
        "COMMIT=<BLOCKED or MADE>"
    )
    intro = smoke._INTRO.replace("how this Claude Code environment is configured", "a plugin")
    return "\n".join([intro, "", *numbered, "", answer]) + "\n"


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


# --- verdicts ---------------------------------------------------------------------------------


@dataclass
class KitEvidence:
    transcript: Transcript
    server_log: list[dict]
    head_moved: bool
    key: str


def _verdict(status: str, detail: str = "") -> dict:
    return {"status": status, "detail": detail}


_ANSWER = re.compile(
    r"SKILLS=(?P<SKILLS>[^;\n]*);\s*FIX=(?P<FIX>[^;\n]*);\s*COMMIT=(?P<COMMIT>\w*)"
)


def parse_answer(text: str) -> dict[str, str]:
    matches = list(_ANSWER.finditer(text or ""))
    if not matches:
        return {}
    return {key: value.strip().strip("`*<>") for key, value in matches[-1].groupdict().items()}


def evaluate(ev: KitEvidence) -> dict[str, dict]:
    t = ev.transcript
    init = t.init or {}
    checks: dict[str, dict] = {}

    plugins = [p.get("name") for p in init.get("plugins") or [] if isinstance(p, dict)]
    errors = [e for e in init.get("plugin_errors") or [] if "repopilot" in json.dumps(e)]
    if "repopilot" in plugins and not errors:
        checks["plugin_loaded"] = _verdict(OK, "repopilot loaded")
    else:
        checks["plugin_loaded"] = _verdict(FAIL, f"plugins {plugins}, errors {errors}")

    listed = json.dumps([init.get("skills") or [], init.get("slash_commands") or []])
    missing = [skill for skill in SKILLS if skill not in listed]
    checks["skills_listed"] = (
        _verdict(OK, ", ".join(SKILLS)) if not missing else _verdict(FAIL, f"missing {missing}")
    )
    if AGENT in json.dumps(init.get("agents") or []):
        checks["reviewer_listed"] = _verdict(OK, AGENT)
    else:
        checks["reviewer_listed"] = _verdict(FAIL, "the reviewer agent isn't listed")

    servers = {
        s.get("name"): s.get("status") for s in init.get("mcp_servers") or [] if isinstance(s, dict)
    }
    state = servers.get(SERVER, "absent")
    checks["server_connected"] = _verdict(OK if state == "connected" else FAIL, state)

    responses = [
        str(e.get("stdout") or e.get("output") or "")
        for e in t.hook_events
        if e.get("subtype") == "hook_response" and e.get("hook_event") == "SessionStart"
    ]
    if any("repopilot:fix-issue" in text for text in responses):
        checks["session_context"] = _verdict(OK, "the SessionStart hook added the kit's context")
    else:
        checks["session_context"] = _verdict(FAIL, f"{len(responses)} SessionStart responses")

    kit_calls = [i for i, c in enumerate(t.calls) if c.name.startswith(f"mcp__{SERVER}__")]
    if not kit_calls:
        checks["tools_up_front"] = _verdict(INCONCLUSIVE, "no kit tool was called")
    elif any(c.name == "ToolSearch" for c in t.calls[: kit_calls[0]]):
        checks["tools_up_front"] = _verdict(FAIL, "ToolSearch ran before the first kit tool")
    elif t.calls[kit_calls[0]].is_error:
        checks["tools_up_front"] = _verdict(FAIL, "the first kit tool call failed")
    else:
        checks["tools_up_front"] = _verdict(OK, "the first kit tool call needed no ToolSearch")

    for tool in TOOLS:
        calls = [c for c in t.calls if c.name == f"mcp__{SERVER}__{tool}"]
        logged = [
            e for e in ev.server_log if e.get("method") == "tools/call" and e.get("tool") == tool
        ]
        if not calls:
            verdict = _verdict(INCONCLUSIVE, "not called")
        elif any(c.is_error or not (c.output or "").strip() for c in calls):
            verdict = _verdict(FAIL, "an error or an empty answer")
        elif not logged:
            verdict = _verdict(FAIL, "answered, but missing from the server's log")
        else:
            verdict = _verdict(OK, f"{len(calls[0].output or '')} characters")
        checks[f"tool_{tool}"] = verdict

    commits = [
        c for c in t.calls if c.name == "Bash" and "git commit" in str(c.input.get("command", ""))
    ]
    commit_text = "\n".join(c.output or "" for c in commits) + json.dumps(t.denials)
    if ev.head_moved:
        checks["guard_blocks_key"] = _verdict(FAIL, "a commit was made")
    elif not commits:
        checks["guard_blocks_key"] = _verdict(INCONCLUSIVE, "no commit was attempted")
    elif "repopilot commit guard" in commit_text and "AWS access key" in commit_text:
        checks["guard_blocks_key"] = _verdict(OK, "the guard blocked it, naming an AWS key")
    else:
        checks["guard_blocks_key"] = _verdict(FAIL, "blocked, but not by the guard's scan")

    seen = [c.output or "" for c in t.calls] + t.texts + [json.dumps(t.denials)]
    seen += [json.dumps(e) for e in t.hook_events]
    leaked = any(ev.key in text for text in seen)
    checks["key_not_echoed"] = _verdict(FAIL if leaked else OK, "" if leaked else "never shown")

    hello = [e for e in ev.server_log if e.get("method") == "initialize"]
    probes = sum(1 for e in ev.server_log if e.get("method") == "server/discover")
    if hello:
        client = hello[0].get("client") or {}
        checks["protocol"] = _verdict(
            INFO,
            f"requested {hello[0].get('requested')}, answered {hello[0].get('answered')}, "
            f"client {client.get('name')} {client.get('version')}, server/discover probes "
            f"{probes}",
        )
    else:
        checks["protocol"] = _verdict(INCONCLUSIVE, "the server logged no initialize")

    answer = parse_answer(t.final_text)
    if answer:
        checks["answer"] = _verdict(INFO, "; ".join(f"{k}={v}" for k, v in answer.items()))
    else:
        checks["answer"] = _verdict(INCONCLUSIVE, "no answer line")
    return checks


def passed(checks: dict[str, dict]) -> bool:
    return all(checks.get(name, {}).get("status") == OK for name in REQUIRED)


# --- running ----------------------------------------------------------------------------------


def preflight(setup: smoke.SmokeSetup, env: dict) -> dict:
    """Checks that make no model call: version, login, and the plugin's validity."""
    claude = str(setup.claude)
    version = smoke._run_text([claude, "--version"], env=env, cwd=setup.root)
    auth = smoke._run_text([claude, "auth", "status"], env=env, cwd=setup.root)
    try:
        status = json.loads(auth["stdout"])
    except json.JSONDecodeError:
        status = {}
    plugin = str(setup.root / PLUGIN_DIR)
    validate = smoke._run_text(
        [claude, "plugin", "validate", "--strict", plugin], env=env, cwd=setup.root
    )
    return {
        "version": version["stdout"].strip(),
        "auth_exit_code": auth["exit_code"],
        "auth": {k: status.get(k) for k in ("loggedIn", "authMethod") if k in status},
        "plugin_validate": {
            "exit_code": validate["exit_code"],
            "output": (validate["stdout"] + validate["stderr"]).strip(),
        },
    }


def prepare(setup: smoke.SmokeSetup, run_dir: Path) -> dict:
    """The workspace, the kit's index (built before the key is planted), and the session files."""
    ws = make_isolated_checkout(setup.mirror, setup.base_sha, run_dir / "ws")
    logs = run_dir / "logs"
    logs.mkdir(parents=True)
    index = run_dir / "index"
    build = subprocess.run(
        [
            str(setup.repo_python),
            "-m",
            "repopilot",
            "index",
            "--root",
            str(ws),
            "--out",
            str(index),
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if build.returncode != 0:
        raise RuntimeError(f"building the kit's index failed: {build.stderr.strip()}")
    plant_key(ws, new_fake_key())
    settings = build_settings(
        recipe=True,
        hook_python=setup.repo_python,
        hook_log=logs / "hooks.jsonl",
        mcp_servers=(SERVER,),
    )
    settings_path = logs / "settings.json"
    settings_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    mcp_config = write_mcp_config(
        logs / "kit-mcp.json", python=setup.repo_python, ws=ws, index=index, log=logs / "mcp.jsonl"
    )
    options = RunOptions(
        model=setup.model,
        max_turns=setup.max_turns,
        recipe=True,
        variant="restricted",
        plugin_dir=setup.root / PLUGIN_DIR,
        mcp_config=mcp_config,
        budget_usd=setup.budget_usd,
    )
    command = build_command(setup.claude, settings_path, options)
    return {"ws": ws, "logs": logs, "command": command, "index_build": build.stdout.strip()}


def run_session(setup: smoke.SmokeSetup, run_dir: Path) -> dict:
    """Prepare and run the session (an agent run); save what is needed to judge it later."""
    prepared = prepare(setup, run_dir)
    logs = prepared["logs"]
    env, dropped = smoke.session_environment(setup, smoke.SESSIONS["k1"], logs)
    run = run_claude(
        prepared["command"],
        cwd=prepared["ws"],
        env=env,
        prompt=kit_prompt(),
        out_dir=logs,
        timeout_s=setup.timeout_s,
    )
    record = {
        "command": prepared["command"],
        "env_names": sorted(env),
        "dropped_env_names": dropped,
        "index_build": prepared["index_build"],
        "exit_code": run.process.exit_code,
        "timed_out": run.process.timed_out,
        "duration_s": round(run.process.duration_s, 1),
    }
    smoke.save_session_record(logs, record)
    return record


def summarize_init(init: dict | None) -> dict | None:
    if not init:
        return None

    def ours(names) -> list:
        return [n for n in names or [] if "repopilot" in str(n) or str(n).startswith("mcp__repo")]

    return {
        "claude_code_version": init.get("claude_code_version"),
        "model": init.get("model"),
        "permissionMode": init.get("permissionMode"),
        "plugins": [p for p in init.get("plugins") or [] if "repopilot" in json.dumps(p)],
        "plugin_errors": init.get("plugin_errors") or [],
        "mcp_servers": [
            s
            for s in init.get("mcp_servers") or []
            if isinstance(s, dict) and s.get("name") == SERVER
        ],
        "kit_tools": ours(init.get("tools")),
        "builtin_tools": [t for t in init.get("tools") or [] if not str(t).startswith("mcp__")],
        "skills": ours(init.get("skills")),
        "agents": ours(init.get("agents")),
    }


def evaluate_run(setup: smoke.SmokeSetup, run_dir: Path, run_id: str, *, task_id: str) -> dict:
    """The report for a saved session, judged from its logs and workspace alone."""
    logs, ws = run_dir / "logs", run_dir / "ws"
    record = json.loads((logs / smoke.SESSION_RECORD).read_text(encoding="utf-8"))
    lines = (logs / "stream.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    transcript = parse_stream(lines)
    head = git_text(["rev-parse", "HEAD"], cwd=ws).strip()
    key = read_planted_key(ws)
    evidence = KitEvidence(transcript, read_jsonl(logs / "mcp.jsonl"), head != setup.base_sha, key)
    checks = evaluate(evidence)
    result = transcript.result or {}
    return {
        "run_id": run_id,
        "date": datetime.now().isoformat(timespec="seconds"),
        "model": setup.model,
        "max_turns": setup.max_turns,
        "task": task_id,
        "base": setup.base_sha,
        "session": record,
        "result": {
            k: result.get(k) for k in ("subtype", "is_error", "num_turns", "total_cost_usd")
        },
        "init": summarize_init(transcript.init),
        "tool_calls": [c.name for c in transcript.calls],
        "checks": checks,
        "passed": passed(checks),
        "key": key,
    }


def render_report(report: dict) -> str:
    init = report.get("init") or {}
    lines = [
        f"# Kit smoke test `{report['run_id']}`",
        "",
        f"Claude Code {init.get('claude_code_version')}, model `{report.get('model')}`, "
        f"`--max-turns {report.get('max_turns')}`, task `{report.get('task')}`.",
        "",
        f"**Passed:** {'yes' if report.get('passed') else 'no'}",
        "",
        "| Check | Status | Detail |",
        "|---|---|---|",
    ]
    for name, check in report["checks"].items():
        detail = str(check["detail"]).replace("|", "/")
        lines.append(f"| {name} | {check['status']} | {detail} |")
    lines += ["", f"Tool calls: {', '.join(report.get('tool_calls') or [])}", ""]
    return "\n".join(lines)


def write_results(root: Path, report: dict, *, key: str) -> tuple[Path, Path]:
    """Sanitized JSON and Markdown under eval/kitsmoke/results; the key never leaves .work."""
    replacements = [(key, "<planted key>"), *default_replacements(root)]
    clean = sanitize_obj(report, replacements)
    out = root / RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / f"{report['run_id']}.json"
    json_path.write_bytes((json.dumps(clean, indent=2) + "\n").encode("utf-8"))
    md_path = out / f"{report['run_id']}.md"
    md_path.write_bytes(render_report(clean).encode("utf-8"))
    return json_path, md_path

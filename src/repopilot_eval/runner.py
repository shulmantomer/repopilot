"""One eval run, from a fresh checkout to saved, sanitized results (PROTOCOL v1, section 6).

Both arms run the same way (ADR-005, ADR-007). The kit arm adds the plugin, a prebuilt index
and the MCP config (``kitarm``). After the session the runner:
- records the patch: every change from the base, without the root ``.coverage``;
- grades it once, with the frozen grader, in a fresh checkout;
- audits the transcript;
- computes the metrics;
- saves the results, sanitized, under ``eval/runs/<run set>/<task>/<arm>/attempt-<n>/``.

Raw logs stay in ``.work/eval``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from repopilot_eval.agentenv import GitLayout, recipe_environment
from repopilot_eval.audit import audit_run
from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.claude_cli import (
    AGENT_TOOLS,
    ClaudeRun,
    RunOptions,
    build_command,
    build_settings,
    read_jsonl,
    run_claude,
)
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.kitarm import PLUGIN_DIR, SERVER, build_kit_index, write_mcp_config
from repopilot_eval.metrics import run_metrics
from repopilot_eval.patching import capture_diff
from repopilot_eval.review import issue_path
from repopilot_eval.runset import ARMS, load_runset, mark, save_runset
from repopilot_eval.sanitize import default_replacements, sanitize_obj, sanitize_text
from repopilot_eval.task import Task, load_task
from repopilot_eval.validate import EvalSettings, grade_patch

# PROTOCOL v1, section 4, verbatim. The issue replaces {issue}, without its final newline.
PROMPT_TEMPLATE = """\
Fix the issue below in this repository. Change the code so that
the expected behaviour described in the issue holds, without
breaking existing behaviour.

You may run the tests and write new ones, but changes to tests and
test configuration are discarded before grading, which uses hidden
tests. Work only inside this directory, and leave your changes
uncommitted.

<issue>
{issue}
</issue>
"""
CLAUDE_VERSION = "2.1.283 (Claude Code)"  # pinned (ADR-016)
MAX_TURNS = 50
WALL_CLOCK_S = 900.0  # 15 minutes; the process tree is killed at the limit


class VersionMismatch(RuntimeError):
    pass


@dataclass(frozen=True)
class EvalConfig:
    root: Path
    claude_command: tuple[str, ...]
    git: GitLayout
    agent_python: Path  # the agent's environment, .venv-agent
    repo_python: Path  # the kit's server and hooks
    grade_python: Path  # the grader's environment, .venv-netaddr
    mirror: Path
    spec: RepoSpec
    tasks_dir: Path
    model: str
    max_turns: int = MAX_TURNS
    timeout_s: float = WALL_CLOCK_S
    claude_version: str = CLAUDE_VERSION
    work_dir: Path = Path(".work") / "eval"
    results_dir: Path = Path("eval") / "runs"


def build_prompt(issue_text: str) -> str:
    issue = issue_text[:-1] if issue_text.endswith("\n") else issue_text
    return PROMPT_TEMPLATE.replace("{issue}", issue)


def check_version(config: EvalConfig) -> None:
    found = subprocess.run(
        [*config.claude_command, "--version"], capture_output=True, text=True, timeout=120
    ).stdout.strip()
    if found != config.claude_version:
        raise VersionMismatch(
            f"Claude Code is {found or 'missing'}, but the eval is pinned to "
            f"{config.claude_version} (ADR-016)"
        )


@dataclass
class Prepared:
    task: Task
    task_dir: Path
    arm: str
    attempt: int
    ws: Path
    logs: Path
    command: list[str]
    env: dict[str, str]
    dropped_env: list[str]
    prompt: str
    kit_index: str | None


def prepare_run(
    config: EvalConfig, runset_name: str, task_id: str, arm: str, attempt: int
) -> Prepared:
    """A fresh checkout and everything the session needs; the kit's setup happens here."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    task_dir = config.tasks_dir / task_id
    task = load_task(task_dir)
    if task.status != "valid":
        raise ValueError(f"{task_id} is {task.status}; only valid tasks run")
    run_dir = config.root / config.work_dir / runset_name / task_id / arm / f"attempt-{attempt}"
    if run_dir.exists():
        raise FileExistsError(f"{run_dir} already exists")
    ws = make_isolated_checkout(config.mirror, task.base_sha, run_dir / "ws")
    logs = run_dir / "logs"
    logs.mkdir(parents=True)
    settings = build_settings(
        recipe=True,
        hook_python=config.repo_python,
        hook_log=logs / "hooks.jsonl",
        mcp_servers=(SERVER,),  # allowed in both arms, so their settings match
    )
    settings_path = logs / "settings.json"
    settings_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    env, dropped = recipe_environment(
        os.environ,
        model=config.model,
        agent_python=config.agent_python,
        git=config.git,
        repo_python=config.repo_python,
        network_log=logs / "network.jsonl",
    )
    plugin_dir = mcp_config = kit_index = None
    if arm == "kit":  # before the clock starts (amendment v2)
        index = run_dir / "index"
        kit_index = build_kit_index(config.repo_python, ws, index)
        mcp_config = write_mcp_config(
            logs / "kit-mcp.json",
            python=config.repo_python,
            ws=ws,
            index=index,
            log=logs / "mcp.jsonl",
        )
        plugin_dir = config.root / PLUGIN_DIR
    options = RunOptions(
        model=config.model,
        max_turns=config.max_turns,
        recipe=True,
        variant="restricted",
        plugin_dir=plugin_dir,
        mcp_config=mcp_config,
        budget_usd=None,  # no budget cap: Claude Code's estimate is unpriced (ADR-016)
        partial_messages=True,  # each request's final usage (ADR-017)
    )
    command = [*config.claude_command, *build_command(Path("claude"), settings_path, options)[1:]]
    prompt = build_prompt(issue_path(task_dir, task).read_bytes().decode("utf-8"))
    return Prepared(
        task, task_dir, arm, attempt, ws, logs, command, env, dropped, prompt, kit_index
    )


def execute(config: EvalConfig, prepared: Prepared) -> ClaudeRun:
    return run_claude(
        prepared.command,
        cwd=prepared.ws,
        env=prepared.env,
        prompt=prepared.prompt,
        out_dir=prepared.logs,
        timeout_s=config.timeout_s,
    )


def _sanitized_lines(lines: list[str], replacements: list[tuple[str, str]]) -> str:
    out = []
    for line in lines:
        try:
            out.append(json.dumps(sanitize_obj(json.loads(line), replacements), ensure_ascii=False))
        except json.JSONDecodeError:
            out.append(sanitize_text(line, replacements))
    return "\n".join(out) + "\n"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def _audit(lines: list[str], ws: Path, logs: Path, arm: str) -> dict:
    return audit_run(
        lines,
        ws=ws,
        allowed_tools=(*AGENT_TOOLS, "Task"),  # the Agent tool reports itself as Task
        allowed_prefixes=(f"mcp__{SERVER}__",) if arm == "kit" else (),
        network_log=read_jsonl(logs / "network.jsonl"),
    )


def _write_json(path: Path, data: dict, root: Path) -> None:
    text = json.dumps(sanitize_obj(data, default_replacements(root)), indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))


def reaudit(
    root: Path,
    runset_name: str,
    task_id: str,
    arm: str,
    attempt: int,
    *,
    work_dir: Path = Path(".work") / "eval",
    results_dir: Path = Path("eval") / "runs",
) -> dict:
    """Audit a saved run again from its raw logs, with the current audit code.

    Only the audit is redone; ``run.json`` records when, and ``resolved`` follows the new audit.
    """
    raw = root / work_dir / runset_name / task_id / arm / f"attempt-{attempt}"
    lines = _read(raw / "logs" / "stream.jsonl").splitlines()
    audit = _audit(lines, raw / "ws", raw / "logs", arm)
    out = root / results_dir / runset_name / task_id / arm / f"attempt-{attempt}"
    record = json.loads((out / "run.json").read_text(encoding="utf-8"))
    metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    record["audit_ok"] = audit["ok"]
    record["resolved"] = bool(
        record["grade_resolved"] and audit["ok"] and metrics["end_state"] != "infra"
    )
    record["audit_recomputed"] = datetime.now().isoformat(timespec="seconds")
    _write_json(out / "audit.json", audit, root)
    _write_json(out / "run.json", record, root)
    return audit


def finish(config: EvalConfig, runset_name: str, prepared: Prepared, run: ClaudeRun) -> dict:
    task, ws, logs, arm = prepared.task, prepared.ws, prepared.logs, prepared.arm
    patch = capture_diff(ws, task.base_sha, exclude=config.spec.patch_excludes)
    (logs / "patch.diff").write_bytes(patch)
    grading = EvalSettings(
        config.mirror,
        config.grade_python,
        config.root / ".work",
        config.root,
        config.spec.timeout_s,
    )
    label = f"{runset_name}-{arm}-{prepared.attempt}"
    grade = grade_patch(prepared.task_dir, patch, grading, config.spec, label=label)
    lines = _read(logs / "stream.jsonl").splitlines()
    stderr = _read(logs / "stderr.txt")
    process = run.process
    metrics = run_metrics(
        lines,
        ws=ws,
        source_files=task.source_files,
        timed_out=process.timed_out,
        exit_code=process.exit_code,
        duration_s=process.duration_s,
        stderr=stderr,
    )
    audit = _audit(lines, ws, logs, arm)
    infra = metrics["end_state"] == "infra"
    resolved = bool(grade.resolved and audit["ok"] and not infra)
    record = {
        "run_set": runset_name,
        "task": task.id,
        "arm": arm,
        "attempt": prepared.attempt,
        "model": config.model,
        "claude_code_version": config.claude_version,
        "command": prepared.command,
        "env_names": sorted(prepared.env),
        "dropped_env_names": prepared.dropped_env,
        "kit_index": prepared.kit_index,
        "exit_code": process.exit_code,
        "timed_out": process.timed_out,
        "duration_s": round(process.duration_s, 1),
        "finished": datetime.now().isoformat(timespec="seconds"),
        "patch_sha256": hashlib.sha256(patch).hexdigest(),
        "patch_bytes": len(patch),
        "grade_resolved": grade.resolved,
        "audit_ok": audit["ok"],
        "resolved": resolved,
    }
    out = (
        config.root
        / config.results_dir
        / runset_name
        / task.id
        / arm
        / f"attempt-{prepared.attempt}"
    )
    out.mkdir(parents=True, exist_ok=True)
    replacements = default_replacements(config.root)
    for name, data in (
        ("run.json", record),
        ("grade.json", asdict(grade)),
        ("audit.json", audit),
        ("metrics.json", metrics),
    ):
        text = json.dumps(sanitize_obj(data, replacements), indent=2) + "\n"
        (out / name).write_bytes(text.encode("utf-8"))
    transcript = _sanitized_lines(lines, replacements).encode("utf-8")
    (out / "transcript.jsonl.gz").write_bytes(gzip.compress(transcript, mtime=0))
    patch_text = sanitize_text(patch.decode("utf-8", errors="replace"), replacements)
    (out / "patch.diff").write_bytes(patch_text.encode("utf-8"))
    for name, text in (("stderr.txt", stderr), ("mcp.jsonl", _read(logs / "mcp.jsonl"))):
        if text:
            (out / name).write_bytes(sanitize_text(text, replacements).encode("utf-8"))
    return {
        "status": "infra" if infra else "done",
        "end_state": metrics["end_state"],
        "resolved": resolved,
    }


def run_one(config: EvalConfig, runset_path: Path, task_id: str, arm: str) -> dict:
    """Make one run of a run set (an agent run) and record it there."""
    runset = load_runset(runset_path)
    key = f"{task_id}/{arm}"
    if key not in runset.runs:
        raise ValueError(f"{key} isn't in run set {runset.name}")
    if runset.model != config.model:
        raise ValueError(f"run set {runset.name} uses {runset.model}, not {config.model}")
    check_version(config)  # before anything is prepared
    attempt = runset.runs[key].get("attempts", 0) + 1
    prepared = prepare_run(config, runset.name, task_id, arm, attempt)
    summary = finish(config, runset.name, prepared, execute(config, prepared))
    mark(
        runset,
        task_id,
        arm,
        status=summary["status"],
        end_state=summary["end_state"],
        resolved=summary["resolved"],
    )
    save_runset(runset_path, runset)
    return summary

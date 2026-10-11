"""Closing Phase 3: the Q&A smoke test on ``claude plugin eval``.

Plan: docs/plans/07-phase3-open-items.md. It answers ADR-006's open question: does
``claude plugin eval`` run a Q&A case against the real repo-knowledge server on native Windows?

- **The case** is committed under ``eval/qa/cases``. ``plugin eval`` reads cases only from below
  the plugin folder, and adding them to ``plugin/`` would move its tree away from ``kit-v1``'s.
  So the harness stages a copy of the plugin under ``.work/qa-smoke`` with the case in its
  ``evals/``.
- **The copy's one deviation:** its ``.mcp.json`` and hooks name this Python directly, instead
  of ``${REPOPILOT_PYTHON:-python3}``. ``plugin eval`` passes a run only an allowlisted
  environment, which withholds ``REPOPILOT_PYTHON``, and on this laptop ``python3`` is only the
  Microsoft Store alias. The server also gets ``--log``, for its request log. Every other file
  is byte-identical, and the deviations are recorded.
- **The workspace** comes from the case's Bash scaffold. It clones the local mirror at the golden
  set's commit.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import yaml

from repopilot_eval.agentenv import GitLayout, agent_environment, system_dirs
from repopilot_eval.kitarm import PLUGIN_DIR, SERVER
from repopilot_eval.sanitize import default_replacements, sanitize_obj

CASES_DIR = Path("eval") / "qa" / "cases"
RESULTS_DIR = Path("eval") / "qa" / "smoke" / "results"
WORK_DIR = Path(".work") / "qa-smoke"
GOLDEN = Path("eval") / "rag" / "golden-v1.yaml"
EVAL_DIR = "evals"
SCAFFOLD = "scaffold.sh"
LAUNCHER = "${REPOPILOT_PYTHON:-python3}"  # what the kit's .mcp.json and hooks start
TOOLS_GRANT = f"mcp__plugin_repopilot_{SERVER}__*"
COST_CEILING_USD = 5  # a backstop on Claude Code's estimate, ~35x too high for Haiku 5.5
DEFAULT_CASE = "g10-is-global"


def golden_commit(root: Path) -> str:
    """The commit the golden set was written at: the case's questions are about it."""
    return yaml.safe_load((root / GOLDEN).read_text(encoding="utf-8"))["commit"]


def stage_plugin(root: Path, dest: Path, *, python: Path, server_log: Path) -> list[str]:
    """Copy ``plugin/`` to ``dest`` and point its launcher at ``python``; the deviations made."""
    shutil.copytree(root / PLUGIN_DIR, dest)
    mcp_path = dest / ".mcp.json"
    mcp = json.loads(mcp_path.read_text(encoding="utf-8"))
    server = mcp["mcpServers"][SERVER]
    if server.get("command") != LAUNCHER:
        raise ValueError(f"the server's launcher is {server.get('command')!r}, not {LAUNCHER!r}")
    server["command"] = str(python)
    server["args"] = [*server["args"], "--log", str(server_log)]
    mcp_path.write_bytes((json.dumps(mcp, indent=2) + "\n").encode("utf-8"))

    hooks_path = dest / "hooks" / "hooks.json"
    hooks = json.loads(hooks_path.read_text(encoding="utf-8"))
    replaced = 0
    for entries in hooks["hooks"].values():
        for entry in entries:
            for hook in entry["hooks"]:
                quoted = f'"{LAUNCHER}"'
                if quoted not in hook.get("command", ""):
                    raise ValueError(f"a hook's launcher isn't {quoted}: {hook.get('command')!r}")
                hook["command"] = hook["command"].replace(quoted, f'"{python.as_posix()}"')
                replaced += 1
    hooks_path.write_bytes((json.dumps(hooks, indent=2) + "\n").encode("utf-8"))
    return [
        f".mcp.json: the server's command {LAUNCHER} -> this Python; its args gain --log",
        f"hooks/hooks.json: {replaced} hook commands start this Python instead of {LAUNCHER}",
    ]


def stage_case(root: Path, case: str, evals_dir: Path, *, mirror: Path, commit: str) -> Path:
    """Copy a committed case into ``evals_dir``, filling in its scaffold's mirror and commit."""
    staged = evals_dir / case
    shutil.copytree(root / CASES_DIR / case, staged)
    scaffold = staged / SCAFFOLD
    text = scaffold.read_bytes().decode("utf-8")
    if "@MIRROR@" not in text or "@COMMIT@" not in text:
        raise ValueError(f"{scaffold} isn't a template: no @MIRROR@ or @COMMIT@")
    text = text.replace("@MIRROR@", mirror.as_posix()).replace("@COMMIT@", commit)
    scaffold.write_bytes(text.encode("utf-8"))
    return staged


def check_scaffold(bash: Path, scaffold: Path, ws: Path) -> dict:
    """Run a staged scaffold with Git Bash in an empty folder, as ``plugin eval`` would."""
    ws.mkdir(parents=True)
    home = ws.parent / f"{ws.name}-home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home)}  # no user git config, as in a run's temp home
    done = subprocess.run(
        [str(bash), str(scaffold)], cwd=ws, env=env, capture_output=True, text=True, timeout=120
    )

    def git_out(*args: str) -> str:
        out = subprocess.run(["git", *args], cwd=ws, env=env, capture_output=True, text=True)
        return out.stdout.strip()

    return {
        "exit_code": done.returncode,
        "stderr": done.stderr.strip(),
        "head": git_out("rev-parse", "HEAD") if done.returncode == 0 else None,
        "remotes": git_out("remote") if done.returncode == 0 else None,
    }


def eval_environment(base: Mapping[str, str], *, git: GitLayout) -> tuple[dict, list[str]]:
    """The allowlist, with Git Bash first on PATH (never WSL's ``bash``) and updates locked."""
    path = [git.bash.parent, git.cmd_dir, *system_dirs(base)]
    extra = {
        "DISABLE_UPDATES": "1",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_GIT_BASH_PATH": str(git.bash),
    }
    return agent_environment(base, path=path, extra=extra)


def eval_command(
    claude: Path, plugin: Path, out_dir: Path, *, model: str, judge_model: str, runs: int
) -> list[str]:
    # The target comes first: --allow-tools takes a list and would swallow it.
    return [
        str(claude),
        "plugin",
        "eval",
        str(plugin),
        "--runs",
        str(runs),
        "--model",
        model,
        "--judge-model",
        judge_model,
        "--mocks",
        "off",
        "--allow-tools",
        TOOLS_GRANT,
        "--scaffold",
        "--trust-plugin",
        "--no-publish",
        "--threshold",
        "0",
        "--max-cost-usd",
        str(COST_CEILING_USD),
        "--output-dir",
        str(out_dir),
    ]


def run_eval(command: list[str], *, env: dict, cwd: Path, logs: Path, timeout_s: float) -> dict:
    """Run ``claude plugin eval`` (agent runs); its output is saved in ``logs``."""
    logs.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout_s,
        )
        exit_code, stdout, stderr, timed_out = done.returncode, done.stdout, done.stderr, False
    except subprocess.TimeoutExpired as expired:
        exit_code, timed_out = None, True
        stdout, stderr = expired.stdout or b"", expired.stderr or b""
    (logs / "eval-stdout.txt").write_bytes(stdout)
    (logs / "eval-stderr.txt").write_bytes(stderr)
    return {
        "exit_code": exit_code,
        "timed_out": timed_out,
        "duration_s": round(time.monotonic() - started, 1),
    }


# --- results ----------------------------------------------------------------------------------


def _graders(run: dict) -> list[dict]:
    found = run.get("graders") or run.get("graderResults") or run.get("grades") or []
    return [
        {key: grader.get(key) for key in ("name", "passed", "scored")}
        for grader in found
        if isinstance(grader, dict)
    ]


def _run(run: dict) -> dict:
    summary = {"score": run.get("score"), "error": run.get("error"), "graders": _graders(run)}
    for key in ("aborted", "skippedPaidGraders", "numTurns", "turns", "durationSeconds"):
        if key in run:
            summary[key] = run[key]
    return summary


def summarize(aggregate: dict, server_log: list[dict]) -> dict:
    """What the smoke test reports, from ``aggregate-result.json`` and the server's log."""
    cases = []
    for case in aggregate.get("cases") or []:
        scores = case.get("aggregates") or {}
        arms = {
            arm: [_run(run) for run in runs if isinstance(run, dict)]
            for arm, runs in (case.get("arms") or {}).items()
        }
        cases.append(
            {
                "name": case.get("name"),
                "score": scores.get("score"),
                "delta": scores.get("delta"),
                "arms": arms,
            }
        )
    calls = Counter(e.get("tool") for e in server_log if e.get("method") == "tools/call")
    return {
        "schema_version": aggregate.get("schemaVersion"),
        "claude_version": aggregate.get("claudeVersion"),
        "partial": aggregate.get("partial"),
        "partial_reason": aggregate.get("partialReason"),
        "cost_usd_claude_code_estimate": aggregate.get("costUsd"),
        "duration_s": aggregate.get("durationSeconds"),
        "aggregates": aggregate.get("aggregates"),
        "cases": cases,
        "server_calls": dict(calls),
    }


def render_summary(report: dict) -> str:
    summary = report["summary"]
    lines = [
        f"# Q&A smoke test on `claude plugin eval`: `{report['run_id']}`",
        "",
        f"Claude Code {summary.get('claude_version')}, model `{report['model']}`, judge "
        f"`{report['judge_model']}`, {report['runs']} run per arm, case `{report['case']}` at "
        f"`{report['commit'][:10]}`. Exit code {report['eval']['exit_code']}, "
        f"{report['eval']['duration_s']} s.",
        "",
        "**The staged plugin's deviations from `plugin/`:**",
        *(f"- {line}" for line in report["deviations"]),
        "",
    ]
    for case in summary["cases"]:
        lines += [
            f"## {case['name']}: score {case['score']}, delta {case['delta']}",
            "",
            "| Arm | Run | Score | Error | Graders |",
            "|---|---|---|---|---|",
        ]
        for arm, runs in case["arms"].items():
            for number, run in enumerate(runs, 1):
                graders = ", ".join(
                    f"{g['name']} {'pass' if g['passed'] else 'fail'}"
                    + ("" if g.get("scored", True) else " (indicator)")
                    for g in run["graders"]
                )
                error = str(run["error"] or "").replace("|", "/")
                lines.append(f"| {arm} | {number} | {run['score']} | {error} | {graders} |")
        lines.append("")
    calls = ", ".join(f"{tool} {n}" for tool, n in summary["server_calls"].items()) or "none"
    lines += [f"The real server's logged tool calls: {calls}.", ""]
    return "\n".join(lines)


def write_results(root: Path, report: dict, aggregate: dict | None) -> list[Path]:
    """Sanitized summary (JSON, Markdown) and ``aggregate-result.json`` under eval/qa/smoke."""
    replacements = default_replacements(root)
    out = root / RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    clean = sanitize_obj(report, replacements)
    paths = [out / f"{report['run_id']}.json", out / f"{report['run_id']}.md"]
    paths[0].write_bytes((json.dumps(clean, indent=2) + "\n").encode("utf-8"))
    paths[1].write_bytes(render_summary(clean).encode("utf-8"))
    if aggregate is not None:
        raw = out / f"{report['run_id']}.aggregate-result.json"
        raw.write_bytes(
            (json.dumps(sanitize_obj(aggregate, replacements), indent=2) + "\n").encode("utf-8")
        )
        paths.append(raw)
    return paths


def new_report(run_id: str, *, case: str, commit: str, model: str, judge_model: str, runs: int):
    return {
        "run_id": run_id,
        "date": datetime.now().isoformat(timespec="seconds"),
        "case": case,
        "commit": commit,
        "model": model,
        "judge_model": judge_model,
        "runs": runs,
    }

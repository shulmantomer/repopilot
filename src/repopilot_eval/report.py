"""A run set's report (PROTOCOL v1, section 8), built from its saved results alone.

The latest attempt of each run counts: an infrastructure error's rerun replaces it. A run that
is still missing is listed, never filled in.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from repopilot_eval.runset import load_runset

ARM_ORDER = ("kit", "vanilla")
METRICS = (
    "turns",
    "api_requests",
    "total_tokens",
    "cost_usd",
    "wall_time_s",
    "files_read_before_first_edit",
)


def latest_attempts(runset_dir: Path) -> dict[tuple[str, str], dict]:
    """(task, arm) -> the latest attempt's number, metrics and run record."""
    found = {}
    for task_dir in sorted(p for p in runset_dir.iterdir() if p.is_dir()):
        for arm_dir in sorted(p for p in task_dir.iterdir() if p.is_dir()):
            attempts = sorted(
                (int(p.name.split("-", 1)[1]), p) for p in arm_dir.glob("attempt-*") if p.is_dir()
            )
            if not attempts:
                continue
            number, path = attempts[-1]
            found[(task_dir.name, arm_dir.name)] = {
                "attempt": number,
                "metrics": json.loads((path / "metrics.json").read_text(encoding="utf-8")),
                "run": json.loads((path / "run.json").read_text(encoding="utf-8")),
            }
    return found


def paired(outcomes: dict[tuple[str, str], bool], tasks: list[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {"both": [], "kit_only": [], "vanilla_only": [], "neither": []}
    for task in tasks:
        kit, vanilla = outcomes[(task, "kit")], outcomes[(task, "vanilla")]
        key = (
            "both"
            if kit and vanilla
            else "kit_only"
            if kit
            else "vanilla_only"
            if vanilla
            else "neither"
        )
        groups[key].append(task)
    return groups


def metric_value(metrics: dict, name: str) -> float | None:
    if name == "total_tokens":
        tokens = metrics.get("tokens") or {}
        return sum(tokens.values()) if tokens else None
    return metrics.get(name)


def _median(values: list) -> float | None:
    present = [v for v in values if v is not None]
    return round(statistics.median(present), 6) if present else None


def _differences(rows: dict[tuple[str, str], dict], tasks: list[str]) -> dict:
    out = {}
    for name in METRICS:
        per_task = {}
        for task in tasks:
            kit, vanilla = rows[(task, "kit")][name], rows[(task, "vanilla")][name]
            if kit is not None and vanilla is not None:
                per_task[task] = round(kit - vanilla, 6)
        out[name] = {"per_task": per_task, "median": _median(list(per_task.values()))}
    return out


def build_report(runset_dir: Path) -> dict:
    runset = load_runset(runset_dir / "run-set.json")
    runs = latest_attempts(runset_dir)
    rows: dict[tuple[str, str], dict] = {}
    missing = []
    for task in runset.tasks:
        for arm in ARM_ORDER:
            run = runs.get((task, arm))
            if run is None:
                missing.append([task, arm])
                continue
            metrics = run["metrics"]
            rows[(task, arm)] = {
                "task": task,
                "arm": arm,
                "attempt": run["attempt"],
                "resolved": bool(run["run"].get("resolved")),
                "audit_ok": run["run"].get("audit_ok"),
                "end_state": metrics.get("end_state"),
                "first_edit_in_fix_files": metrics.get("first_edit_in_fix_files"),
                "inexact_output_requests": metrics.get("inexact_output_requests"),
                "kit": metrics.get("kit") or {},
                **{name: metric_value(metrics, name) for name in METRICS},
            }
    complete = [t for t in runset.tasks if (t, "kit") in rows and (t, "vanilla") in rows]
    outcomes = {key: row["resolved"] for key, row in rows.items()}
    pairs = paired(outcomes, complete)
    return {
        "run_set": runset.name,
        "split": runset.split,
        "model": runset.model,
        "claude_code_version": runset.claude_code_version,
        "kit_commit": runset.kit_commit,
        "seed": runset.seed,
        "tasks": runset.tasks,
        "rows": list(rows.values()),
        "resolved": {
            arm: sum(1 for (_, a), ok in outcomes.items() if a == arm and ok) for arm in ARM_ORDER
        },
        "paired": pairs,
        "medians": {
            arm: {
                name: _median([r[name] for r in rows.values() if r["arm"] == arm])
                for name in METRICS
            }
            for arm in ARM_ORDER
        },
        "differences": _differences(rows, complete),
        "both_resolved": {"tasks": pairs["both"], "differences": _differences(rows, pairs["both"])},
        "missing": missing,
    }


def _cell(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") if value % 1 else f"{value:.0f}"
    return str(value)


def _kit_cell(kit: dict) -> str:
    parts = [f"{tool} {n}" for tool, n in sorted((kit.get("mcp_calls") or {}).items())]
    parts += [f"{skill} {n}" for skill, n in sorted((kit.get("skills") or {}).items())]
    if kit.get("reviewer_calls"):
        parts.append(f"reviewer {kit['reviewer_calls']}")
    return ", ".join(parts) or "-"


def render_report(report: dict) -> str:
    label = "DEV" if report["split"] == "dev" else "TEST"
    n = len(report["tasks"])
    pairs = report["paired"]
    lines = [
        f"# Run set `{report['run_set']}` ({label})",
        "",
        f"Model `{report['model']}`, {report['claude_code_version']}, kit "
        f"`{report['kit_commit'][:10]}`, arm-order seed {report['seed']}.",
    ]
    if label == "DEV":
        lines.append("Dev results are reported separately and never pooled with test results.")
    resolved = report["resolved"]
    lines += [
        "",
        "## Resolved",
        f"- kit {resolved['kit']} of {n}, vanilla {resolved['vanilla']} of {n}.",
        "- "
        + "; ".join(
            f"{name.replace('_', ' ')}: {', '.join(tasks) or 'none'}"
            for name, tasks in pairs.items()
        ),
        "",
        "## Runs",
        "| Task | Arm | Resolved | End | Turns | Requests | Tokens | Cost (USD) | Wall (s) "
        "| Files read before first edit | First edit in fix files | Audit ok | Kit usage |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["rows"]:
        cells = [
            row["task"],
            row["arm"],
            _cell(row["resolved"]),
            row["end_state"] or "-",
            _cell(row["turns"]),
            _cell(row["api_requests"]),
            _cell(row["total_tokens"]),
            _cell(row["cost_usd"]),
            _cell(row["wall_time_s"]),
            _cell(row["files_read_before_first_edit"]),
            _cell(row["first_edit_in_fix_files"]),
            _cell(row["audit_ok"]),
            _kit_cell(row["kit"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Medians and differences (kit minus vanilla)",
        "| Metric | kit median | vanilla median | median difference | both resolved |",
        "|---|---|---|---|---|",
    ]
    for name in METRICS:
        lines.append(
            f"| {name} | {_cell(report['medians']['kit'][name])} | "
            f"{_cell(report['medians']['vanilla'][name])} | "
            f"{_cell(report['differences'][name]['median'])} | "
            f"{_cell(report['both_resolved']['differences'][name]['median'])} |"
        )
    if report["missing"]:
        lines += ["", "Missing runs: " + ", ".join(f"{t}/{a}" for t, a in report["missing"])]
    return "\n".join(lines) + "\n"

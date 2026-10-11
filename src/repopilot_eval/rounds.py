"""The follow-up's analysis: the test tasks over repeated rounds (``eval/PROTOCOL-rounds.md``).

Tasks are the units. Each task's runs are summed up per arm (a resolved count, each metric's
median), the arms are compared task by task, and an exact sign-flip test asks how often the
per-task differences would sum as far from zero if the arm labels didn't matter. Section 4 of
the follow-up fixes every choice made here.
"""

from __future__ import annotations

import itertools
import statistics
from collections import Counter
from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path

from repopilot_eval.kitsmoke import SKILLS as KIT_SKILLS
from repopilot_eval.kitsmoke import TOOLS as KIT_TOOLS
from repopilot_eval.protocol import FOLLOW_UP_FILE, follow_up, round_run_set
from repopilot_eval.report import ARM_ORDER, METRICS, latest_attempts, metric_value
from repopilot_eval.runset import load_runset

RUNS_DIR = Path("eval") / "runs"
H2_METRICS = ("turns", "total_tokens", "cost_usd", "files_read_before_first_edit")
FIRST_EDIT = "first_edit_in_fix_files"  # the fifth H2 metric: a count of runs per task
DESCRIPTIVE = ("api_requests", "wall_time_s")
SPREAD = ("turns", "total_tokens", "cost_usd", "wall_time_s")
BOTH_RESOLVED = ("total_tokens", "cost_usd")


def sign_flip_p(differences: Iterable) -> float:
    """Exact two-sided p: the share of sign assignments whose sum is as far from zero.

    The values become exact fractions first, so sums that are equal tie exactly.
    """
    values = [Fraction(str(value)) for value in differences]
    observed = abs(sum(values))
    hits = sum(
        1
        for signs in itertools.product((1, -1), repeat=len(values))
        if abs(sum(sign * value for sign, value in zip(signs, values, strict=True))) >= observed
    )
    return hits / 2 ** len(values)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm's step-down adjustment: the k-th smallest p times (m - k + 1), kept monotone."""
    ordered = sorted(pvalues.items(), key=lambda item: (item[1], item[0]))
    adjusted, running = {}, 0.0
    for rank, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - rank) * p))
        adjusted[name] = running
    return {name: adjusted[name] for name in pvalues}


def _median(values: list) -> float | None:
    present = [value for value in values if value is not None]
    return round(statistics.median(present), 6) if present else None


def kit_usage(kit_runs: list[dict]) -> dict:
    """Which parts of the kit the kit runs used (PROTOCOL v1, section 8, item 5)."""
    kits = [run.get("kit") or {} for run in kit_runs]

    def used(name: str, group: str) -> int:
        return sum(1 for kit in kits if (kit.get(group) or {}).get(name))

    return {
        "runs": len(kits),
        "runs_using_the_kit": sum(1 for kit in kits if kit.get("mcp_calls") or kit.get("skills")),
        "skill_runs": {skill: used(skill, "skills") for skill in KIT_SKILLS},
        "tool_runs": {tool: used(tool, "mcp_calls") for tool in KIT_TOOLS},
        "reviewer_runs": sum(1 for kit in kits if kit.get("reviewer_calls")),
        "session_context_runs": sum(1 for kit in kits if kit.get("session_context")),
    }


def round_dirs(root: Path) -> dict[int, Path]:
    """Round 1, and every round the follow-up registers whose run set has begun."""
    path = root / FOLLOW_UP_FILE
    registered = follow_up(path.read_text(encoding="utf-8") if path.exists() else None).rounds
    found = {}
    for number in (1, *registered):
        rel = RUNS_DIR / round_run_set(number)
        if (root / rel / "run-set.json").exists():
            found[number] = rel
    return found


def _record(run: dict) -> dict:
    metrics = run["metrics"]
    return {
        "resolved": bool(run["run"].get("resolved")),
        "audit_ok": run["run"].get("audit_ok"),
        "grade_resolved": bool(run["run"].get("grade_resolved")),
        "end_state": metrics.get("end_state"),
        FIRST_EDIT: bool(metrics.get(FIRST_EDIT)),
        "claude_code_estimate_usd": metrics.get("claude_code_estimate_usd"),
        "tool_calls": metrics.get("tool_calls") or {},
        "kit": metrics.get("kit") or {},
        **{name: metric_value(metrics, name) for name in METRICS},
    }


def load_runs(root: Path, rounds: dict[int, Path]) -> tuple[list[str], dict]:
    """The tasks, and (task, arm, round) -> run. A round with a missing run is refused."""
    tasks = load_runset(root / rounds[min(rounds)] / "run-set.json").tasks
    runs = {}
    for number, rel in sorted(rounds.items()):
        found = latest_attempts(root / rel)
        missing = [f"{t}/{a}" for t in tasks for a in ARM_ORDER if (t, a) not in found]
        if missing:
            raise ValueError(f"round {number} ({rel.as_posix()}) is missing {', '.join(missing)}")
        for (task, arm), run in found.items():
            runs[(task, arm, number)] = _record(run)
    return tasks, runs


def _signs(differences: dict) -> dict:
    return {
        "kit_higher": sum(1 for d in differences.values() if d > 0),
        "kit_lower": sum(1 for d in differences.values() if d < 0),
    }


def counted(tasks: list[str], runs: dict, rounds: list[int], name: str) -> dict:
    """Per task, how many runs of each arm have ``name`` true, and the sign-flip test."""
    per_task = {
        task: {
            arm: sum(1 for number in rounds if runs[(task, arm, number)][name]) for arm in ARM_ORDER
        }
        for task in tasks
    }
    differences = {task: c["kit"] - c["vanilla"] for task, c in per_task.items()}
    return {
        "per_task": per_task,
        "totals": {arm: sum(c[arm] for c in per_task.values()) for arm in ARM_ORDER},
        "out_of": len(tasks) * len(rounds),
        "differences": differences,
        "median_difference": _median(list(differences.values())),
        **_signs(differences),
        "p": sign_flip_p(differences.values()),
    }


def compare(tasks: list[str], runs: dict, rounds: list[int]) -> dict:
    """H1 and H2 over ``rounds`` (the follow-up, section 4, items 1 and 2)."""

    def values(task: str, arm: str, name: str) -> list:
        return [runs[(task, arm, number)][name] for number in rounds]

    h1 = counted(tasks, runs, rounds, "resolved")
    h1["p"] = round(h1["p"], 6)
    h2 = {}
    for name in (*H2_METRICS, *DESCRIPTIVE):
        medians = {
            task: {arm: _median(values(task, arm, name)) for arm in ARM_ORDER} for task in tasks
        }
        differences = {
            task: round(m["kit"] - m["vanilla"], 6)
            for task, m in medians.items()
            if m["kit"] is not None and m["vanilla"] is not None
        }
        h2[name] = {
            "medians": medians,
            "differences": differences,
            "median_difference": _median(list(differences.values())),
            **_signs(differences),
            "tasks": len(differences),
        }
        if name in H2_METRICS:
            h2[name]["p"] = sign_flip_p(differences.values())
    h2[FIRST_EDIT] = counted(tasks, runs, rounds, FIRST_EDIT)
    tested = (*H2_METRICS, FIRST_EDIT)
    for name, adjusted in holm({name: h2[name]["p"] for name in tested}).items():
        h2[name]["p"] = round(h2[name]["p"], 6)
        h2[name]["p_holm"] = round(adjusted, 6)

    both = {}
    for name in BOTH_RESOLVED:
        differences = {}
        for task in tasks:
            shared = [
                number
                for number in rounds
                if runs[(task, "kit", number)]["resolved"]
                and runs[(task, "vanilla", number)]["resolved"]
            ]
            kit = _median([runs[(task, "kit", number)][name] for number in shared])
            vanilla = _median([runs[(task, "vanilla", number)][name] for number in shared])
            if kit is not None and vanilla is not None:
                differences[task] = round(kit - vanilla, 6)
        both[name] = {
            "differences": differences,
            "median_difference": _median(list(differences.values())),
            **_signs(differences),
            "tasks": len(differences),
        }
    return {"rounds": list(rounds), "h1": h1, "h2": h2, "both_resolved": both}


def variation(tasks: list[str], runs: dict, rounds: list[int]) -> dict:
    """How much the runs of one task vary (the follow-up, section 4, item 3)."""
    varied = [
        f"{task}/{arm}"
        for task in tasks
        for arm in ARM_ORDER
        if len({runs[(task, arm, number)]["resolved"] for number in rounds}) > 1
    ]
    spread, single = {}, {}
    for name in SPREAD:
        spread[name] = {}
        for arm in ARM_ORDER:
            ranges = []
            for task in tasks:
                present = [
                    runs[(task, arm, number)][name]
                    for number in rounds
                    if runs[(task, arm, number)][name] is not None
                ]
                middle = statistics.median(present) if present else None
                if middle:
                    ranges.append((max(present) - min(present)) / middle)
            spread[name][arm] = _median(ranges)
        pairs = [
            (runs[(task, "kit", number)][name], runs[(task, "vanilla", number)][name])
            for task in tasks
            for number in rounds
        ]
        pairs = [(kit, vanilla) for kit, vanilla in pairs if None not in (kit, vanilla)]
        single[name] = {
            "kit_higher": sum(1 for kit, vanilla in pairs if kit > vanilla),
            "kit_lower": sum(1 for kit, vanilla in pairs if kit < vanilla),
            "pairs": len(pairs),
        }
    per_round = {
        str(number): {
            arm: sum(1 for task in tasks if runs[(task, arm, number)]["resolved"])
            for arm in ARM_ORDER
        }
        for number in rounds
    }
    return {
        "outcomes_varied": varied,
        "relative_range": spread,
        "resolved_per_round": per_round,
        "single_runs": single,
    }


def rounds_summary(root: Path, rounds: dict[int, Path]) -> dict:
    """The follow-up's numbers: every round pooled, the new rounds alone, and the variation."""
    tasks, runs = load_runs(root, rounds)
    numbers = sorted(rounds)
    new = [number for number in numbers if number != 1]

    def total(key: str, arm: str | None = None, among: list[int] = numbers) -> float:
        return round(
            sum(
                run[key] or 0
                for (_task, a, number), run in runs.items()
                if arm in (None, a) and number in among
            ),
            6,
        )

    cost, estimate = total("cost_usd"), total("claude_code_estimate_usd")
    ordered = sorted(runs.items())
    grader = counted(tasks, runs, numbers, "grade_resolved")
    return {
        "source": [
            FOLLOW_UP_FILE.as_posix(),
            *(f"{rel.as_posix()}/run-set.json" for _number, rel in sorted(rounds.items())),
        ],
        "run_sets": {str(number): rel.as_posix() for number, rel in sorted(rounds.items())},
        "runs_per_arm": len(numbers),
        "tasks": tasks,
        "runs": len(runs),
        **compare(tasks, runs, numbers),
        "new_rounds_only": compare(tasks, runs, new) if new else None,
        # Not pre-registered: H1 by the grader alone, to show what the audit rule changed.
        "post_hoc": {
            "grader_only": {
                **grader,
                "p": round(grader["p"], 6),
                "note": "post hoc: resolved by the grader alone, ignoring audit violations",
            }
        },
        "audit_failures": [
            {"task": task, "arm": arm, "round": number}
            for (task, arm, number), run in ordered
            if not run["audit_ok"]
        ],
        "variation": variation(tasks, runs, numbers),
        "medians": {
            arm: {
                name: _median([run[name] for (_t, a, _n), run in ordered if a == arm])
                for name in METRICS
            }
            for arm in ARM_ORDER
        },
        "totals": {
            "cost_usd": {arm: total("cost_usd", arm) for arm in ARM_ORDER}
            | {"all": cost, "new_rounds": total("cost_usd", among=new)},
            "claude_code_estimate_usd": {
                arm: total("claude_code_estimate_usd", arm) for arm in ARM_ORDER
            }
            | {"all": estimate},
            "wall_time_s": {arm: total("wall_time_s", arm) for arm in ARM_ORDER}
            | {"all": total("wall_time_s"), "new_rounds": total("wall_time_s", among=new)},
            "estimate_over_cost": round(estimate / cost, 1) if cost else None,
        },
        "kit_usage": kit_usage([run for (_t, arm, _n), run in ordered if arm == "kit"]),
        "tool_calls": {
            arm: dict(
                sorted(
                    sum(
                        (Counter(run["tool_calls"]) for (_t, a, _n), run in ordered if a == arm),
                        Counter(),
                    ).items()
                )
            )
            for arm in ARM_ORDER
        },
        "audits": {"runs": len(runs), "clean": sum(1 for run in runs.values() if run["audit_ok"])},
        "end_states": dict(sorted(Counter(run["end_state"] for run in runs.values()).items())),
        "rows": [
            {
                "task": task,
                "arm": arm,
                "round": number,
                "resolved": run["resolved"],
                "grade_resolved": run["grade_resolved"],
                "audit_ok": run["audit_ok"],
                FIRST_EDIT: run[FIRST_EDIT],
                **{name: run[name] for name in METRICS},
                "claude_code_estimate_usd": run["claude_code_estimate_usd"],
                "kit": run["kit"],
            }
            for (task, arm, number), run in ordered
        ],
    }

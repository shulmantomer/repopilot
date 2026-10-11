"""Phase 4's final analysis (plan: docs/plans/08-phase4-writeup.md).

- **The arm-equivalence check** (the initial plan's "never cut"). A task's kit run and vanilla
  run must start the same session, apart from the kit itself. It reads each run's ``init``
  event from its committed transcript.
- **``results.json``:** every number the write-up and the share page use. Each section names the
  committed files it comes from. It's rebuilt from committed data alone, with no dates, so a
  rebuild gives the same bytes.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path

from repopilot_eval import rounds
from repopilot_eval.agentenv import RECIPE_EFFORT
from repopilot_eval.kitarm import SERVER
from repopilot_eval.kitsmoke import AGENT as KIT_AGENT
from repopilot_eval.kitsmoke import SKILLS as KIT_SKILLS
from repopilot_eval.kitsmoke import TOOLS as KIT_TOOLS
from repopilot_eval.protocol import KIT_TAG, TEST_SEED
from repopilot_eval.report import ARM_ORDER, METRICS, latest_attempts
from repopilot_eval.runner import CLAUDE_VERSION, MAX_TURNS, WALL_CLOCK_S
from repopilot_eval.task import TASK_FILE, load_task

RESULTS_DIR = Path("docs") / "results"
SHARE_DIR = RESULTS_DIR / "share"  # the share page's datasets
TASKS_DIR = Path("eval") / "tasks"
DECISIONS = Path("docs") / "decisions.md"
PLANS_DIR = Path("docs") / "plans"
RESULTS_FILE = "results.json"
RUN_SETS = {
    "test": Path("eval") / "runs" / "test-haiku",
    "pilot": Path("eval") / "runs" / "pilot-haiku",
}
RAG_RESULTS = Path("eval") / "rag" / "results" / "bm25-dense-hybrid-hybrid-mmr.json"
BM25_BENCHMARK = Path("eval") / "rag" / "results" / "bm25-benchmark.json"
DENSE_COST = Path("eval") / "rag" / "results" / "dense-embedding-cost.json"
SMOKE_RESULTS = Path("eval") / "smoke" / "results"
KIT_SMOKE_RESULTS = Path("eval") / "kitsmoke" / "results"
QA_SMOKE_RESULTS = Path("eval") / "qa" / "smoke" / "results"
EXPECTED_VERSION = "2.1.283"
EXPECTED_MODEL = "claude-haiku-5-5"
PER_RUN_FIELDS = frozenset({"cwd", "session_id", "uuid", "messaging_socket_path"})


def _starts(prefix: str):
    return lambda item: isinstance(item, str) and item.startswith(prefix)


def _named(name: str):
    return lambda item: isinstance(item, dict) and item.get("name") == name


# The init fields where the kit arm may hold more than the vanilla arm, and what counts as kit.
KIT_ITEMS = {
    "agents": _starts("repopilot:"),
    "skills": _starts("repopilot:"),
    "slash_commands": _starts("repopilot:"),
    "tools": _starts(f"mcp__{SERVER}__"),
    "mcp_servers": _named(SERVER),
    "plugins": _named("repopilot"),
}


def _label(item) -> str:
    return item.get("name") if isinstance(item, dict) else item


# --- the arm-equivalence check ----------------------------------------------------------------


def init_event(transcript: Path) -> dict | None:
    with gzip.open(transcript, "rt", encoding="utf-8") as lines:
        for line in lines:
            event = json.loads(line)
            if event.get("type") == "system" and event.get("subtype") == "init":
                return event
    return None


def arm_differences(kit: dict, vanilla: dict) -> dict:
    """The kit run's extra kit items, and any other difference between the two sessions."""
    kit_only, unexpected = {}, []
    for field in sorted(set(kit) | set(vanilla)):
        if field in PER_RUN_FIELDS:
            continue
        ours, theirs = kit.get(field), vanilla.get(field)
        is_kit = KIT_ITEMS.get(field)
        if is_kit and isinstance(ours, list) and isinstance(theirs, list):
            if any(is_kit(item) for item in theirs):
                unexpected.append(f"{field}: the vanilla arm has kit items")
            elif [item for item in ours if not is_kit(item)] != theirs:
                unexpected.append(f"{field}: differs beyond the kit")
            extra = [_label(item) for item in ours if is_kit(item)]
            if extra:
                kit_only[field] = extra
        elif ours != theirs:
            unexpected.append(f"{field}: {json.dumps(ours)} vs {json.dumps(theirs)}")
    return {"kit_only": kit_only, "unexpected": unexpected}


def kit_problems(init: dict) -> list[str]:
    """What a kit run's session must show: the plugin, skills, agent, server and tools."""
    problems = []
    if not any(_named("repopilot")(plugin) for plugin in init.get("plugins") or []):
        problems.append("the repopilot plugin isn't loaded")
    servers = {
        s.get("name"): s.get("status") for s in init.get("mcp_servers") or [] if isinstance(s, dict)
    }
    if servers.get(SERVER) != "connected":
        problems.append(f"the {SERVER} server is {servers.get(SERVER, 'absent')}")
    tools = set(init.get("tools") or [])
    problems += [
        f"no tool mcp__{SERVER}__{t}" for t in KIT_TOOLS if f"mcp__{SERVER}__{t}" not in tools
    ]
    skills = set(init.get("skills") or [])
    problems += [f"no skill {skill}" for skill in KIT_SKILLS if skill not in skills]
    if KIT_AGENT not in (init.get("agents") or []):
        problems.append(f"no agent {KIT_AGENT}")
    return problems


def run_problems(init: dict | None) -> list[str]:
    """Every run must show the pinned Claude Code and the model amendment v2 names."""
    if init is None:
        return ["no init event"]
    problems = []
    if init.get("claude_code_version") != EXPECTED_VERSION:
        problems.append(f"Claude Code {init.get('claude_code_version')}, not {EXPECTED_VERSION}")
    if init.get("model") != EXPECTED_MODEL:
        problems.append(f"model {init.get('model')}, not {EXPECTED_MODEL}")
    return problems


def equivalence(runset_dir: Path) -> dict:
    runs = latest_attempts(runset_dir)
    tasks = sorted({task for task, _arm in runs})
    unexpected: dict[str, list[str]] = {}
    problems: dict[str, list[str]] = {}
    kit_only: set[str] = set()
    pairs = 0
    for task in tasks:
        inits = {}
        for arm in ARM_ORDER:
            if (task, arm) not in runs:
                problems[f"{task}/{arm}"] = ["no run"]
                continue
            attempt = runs[(task, arm)]["attempt"]
            init = init_event(
                runset_dir / task / arm / f"attempt-{attempt}" / "transcript.jsonl.gz"
            )
            found = run_problems(init)
            if init is not None and arm == "kit":
                found += kit_problems(init)
            if found:
                problems[f"{task}/{arm}"] = found
            inits[arm] = init
        if inits.get("kit") and inits.get("vanilla"):
            pairs += 1
            diff = arm_differences(inits["kit"], inits["vanilla"])
            if diff["unexpected"]:
                unexpected[task] = diff["unexpected"]
            kit_only |= set(diff["kit_only"])
    return {
        "pairs": pairs,
        "unexpected": unexpected,
        "problems": problems,
        "kit_only_fields": sorted(kit_only),
    }


# --- results.json -----------------------------------------------------------------------------


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def bugfix_summary(root: Path, rel: Path) -> dict:
    """A run set's numbers: its report, plus the counts and totals the write-up quotes."""
    report = _load(root / rel / "report.json")
    rows = report["rows"]
    kit_rows = [row for row in rows if row["arm"] == "kit"]
    runs = latest_attempts(root / rel)
    diffs = report["differences"]

    def total(key: str, arm: str | None = None) -> float:
        values = [run["metrics"].get(key) or 0 for (_t, a), run in runs.items() if arm in (None, a)]
        return round(sum(values), 6)

    cost, estimate = total("cost_usd"), total("claude_code_estimate_usd")
    rows = [
        {
            **row,
            "claude_code_estimate_usd": runs[(row["task"], row["arm"])]["metrics"].get(
                "claude_code_estimate_usd"
            ),
        }
        for row in rows
    ]

    return {
        "source": [f"{rel.as_posix()}/report.json", f"{rel.as_posix()}/run-set.json"],
        "run_set": report["run_set"],
        "split": report["split"],
        "model": report["model"],
        "claude_code_version": report["claude_code_version"],
        "seed": report["seed"],
        "kit_commit": report["kit_commit"],
        "tasks": report["tasks"],
        "resolved": report["resolved"],
        "resolved_runs": sum(1 for row in rows if row["resolved"]),
        "runs": len(rows),
        "paired": report["paired"],
        "medians": report["medians"],
        "median_differences": {name: diffs[name]["median"] for name in METRICS},
        "both_resolved_tasks": report["both_resolved"]["tasks"],
        "median_differences_both_resolved": {
            name: report["both_resolved"]["differences"][name]["median"] for name in METRICS
        },
        "kit_higher": {
            name: sum(1 for d in diffs[name]["per_task"].values() if d > 0) for name in METRICS
        },
        "kit_lower": {
            name: sum(1 for d in diffs[name]["per_task"].values() if d < 0) for name in METRICS
        },
        "first_edit_in_fix_files": {
            arm: sum(1 for row in rows if row["arm"] == arm and row["first_edit_in_fix_files"])
            for arm in ARM_ORDER
        },
        "kit_usage": rounds.kit_usage(kit_rows),
        "totals": {
            "cost_usd": {arm: total("cost_usd", arm) for arm in ARM_ORDER}
            | {"all": total("cost_usd")},
            "claude_code_estimate_usd": {
                arm: total("claude_code_estimate_usd", arm) for arm in ARM_ORDER
            }
            | {"all": total("claude_code_estimate_usd")},
            "wall_time_s": {arm: total("wall_time_s", arm) for arm in ARM_ORDER}
            | {"all": total("wall_time_s")},
            # Claude Code's unpriced estimate over the cost at list prices (amendment v2).
            "estimate_over_cost": round(estimate / cost, 1) if cost else None,
        },
        "audits": {"runs": len(rows), "clean": sum(1 for row in rows if row["audit_ok"])},
        # How each arm searched and worked: every tool call in its runs, summed.
        "tool_calls": {
            arm: dict(
                sorted(
                    sum(
                        (
                            Counter(run["metrics"].get("tool_calls") or {})
                            for (_t, a), run in runs.items()
                            if a == arm
                        ),
                        Counter(),
                    ).items()
                )
            )
            for arm in ARM_ORDER
        },
        "end_states": dict(sorted(Counter(row["end_state"] for row in rows).items())),
        "rows": rows,
    }


def retrieval_summary(root: Path) -> dict:
    data = _load(root / RAG_RESULTS)

    def scores(block: dict) -> dict:
        return {
            "recall@5": round(block["recall@5"], 4),
            "mrr@10": round(block["mrr@10"], 4),
            "hits@5": round(block["recall@5"] * block["questions"]),  # questions answered in 5
        }

    return {
        "source": RAG_RESULTS.as_posix(),
        "commit": data["commit"],
        "questions": data["modes"]["bm25"]["overall"]["questions"],
        "index_chunks": data["index"],
        "dense_model": data["model"],
        "modes": {
            mode: {
                **scores(block["overall"]),
                "by_category": {cat: scores(b) for cat, b in block["by_category"].items()},
            }
            for mode, block in data["modes"].items()
        },
        "chosen": "bm25",
        "decided_in": "ADR-013",
        "cost": retrieval_cost(root),
    }


def retrieval_cost(root: Path) -> dict:
    """What each retrieval path costs on the development laptop: BM25 measured, dense recorded."""
    bm25, dense = _load(root / BM25_BENCHMARK), _load(root / DENSE_COST)
    return {
        "source": [BM25_BENCHMARK.as_posix(), DENSE_COST.as_posix()],
        "chunks": bm25["chunks"],
        "bm25_index_s": bm25["index_s"]["median"],
        "bm25_engine_s": bm25["engine_s"]["median"],
        "bm25_ready_s": bm25["ready_s"]["median"],
        "bm25_query_ms": bm25["query_ms"]["median"],
        "bm25_query_p95_ms": bm25["query_ms"]["p95"],
        "bm25_queries": bm25["queries"],
        "dense_embed_s": dense["embed_s"],
        "dense_embed_min": round(dense["embed_s"] / 60, 1),
        "dense_peak_memory_gb": dense["peak_memory_gb"],
        "dense_over_bm25_build": round(dense["embed_s"] / bm25["ready_s"]["median"]),
    }


def smoke_summary(root: Path) -> dict:
    isolation = []
    for path in sorted((root / SMOKE_RESULTS).glob("*.json")):
        data = _load(path)
        variant = data["decision"]["variant"]
        isolation.append(
            {
                "run_id": data["run_id"],
                "variant": variant,
                "failures": data["decision"]["failures"].get(variant, []),
                "leaks_reproduced_without_the_recipe": sorted(
                    name for name, seen in data["baseline_reproduced"].items() if seen
                ),
            }
        )
    kit = [
        {"run_id": d["run_id"], "route": d.get("route", "mcp-config"), "passed": d["passed"]}
        for d in (_load(p) for p in sorted((root / KIT_SMOKE_RESULTS).glob("*.json")))
    ]
    plugin_eval = []
    for path in sorted((root / QA_SMOKE_RESULTS).glob("*.json")):
        if path.name.endswith(".aggregate-result.json"):
            continue
        data = _load(path)
        summary = data["summary"]
        plugin_eval.append(
            {
                "run_id": data["run_id"],
                "exit_code": data["eval"]["exit_code"],
                "cases": [
                    {
                        "name": case["name"],
                        "score": case["score"],
                        "delta": case["delta"],
                        "arm_scores": {
                            arm: [run["score"] for run in runs]
                            for arm, runs in case["arms"].items()
                        },
                    }
                    for case in summary["cases"]
                ],
                "server_calls": summary["server_calls"],
            }
        )
    return {
        "source": [
            SMOKE_RESULTS.as_posix(),
            KIT_SMOKE_RESULTS.as_posix(),
            QA_SMOKE_RESULTS.as_posix(),
        ],
        "isolation": isolation,
        "kit": kit,
        "plugin_eval": plugin_eval,
    }


def task_summary(root: Path) -> dict:
    """The frozen task set (tasks-v1): how many tasks, by split and status."""
    tasks = [load_task(path.parent) for path in sorted((root / TASKS_DIR).glob(f"*/{TASK_FILE}"))]
    valid = [t for t in tasks if t.status == "valid"]
    return {
        "source": TASKS_DIR.as_posix(),  # each task's task.yaml
        "built": len(tasks),
        "valid": len(valid),
        "valid_test": sum(1 for t in valid if t.split == "test"),
        "valid_dev": sum(1 for t in valid if t.split == "dev"),
        "excluded": {t.id: t.status_reason for t in tasks if t.status != "valid"},
        "issues_reviewed_by_tomer": sum(1 for t in tasks if t.reviewed_by == "Tomer Shulman"),
    }


def protocol_summary() -> dict:
    """The fixed parameters the runs used, from the code that enforced them."""
    return {
        "source": ["eval/PROTOCOL.md", "src/repopilot_eval/runner.py"],
        "runs_per_arm": 1,  # PROTOCOL v1, section 5
        "max_turns": MAX_TURNS,
        "wall_clock_min": round(WALL_CLOCK_S / 60),
        "effort": RECIPE_EFFORT,
        "claude_code": CLAUDE_VERSION.split()[0],
        "seed": TEST_SEED,
        "kit_tag": KIT_TAG,
    }


def record_summary(root: Path) -> dict:
    """How the build was recorded: decision records and approved plans."""
    decisions = (root / DECISIONS).read_text(encoding="utf-8")
    return {
        "source": [DECISIONS.as_posix(), PLANS_DIR.as_posix()],
        "adrs": sum(1 for line in decisions.splitlines() if line.startswith("## ADR-")),
        "plans": len(list((root / PLANS_DIR).glob("*.md"))),
    }


def rounds_equivalence(root: Path, dirs: dict[int, Path]) -> dict:
    """The arm-equivalence check in every round, with each finding named by its round."""
    checks = {number: equivalence(root / rel) for number, rel in sorted(dirs.items())}
    return {
        "source": [rel.as_posix() for _number, rel in sorted(dirs.items())],
        "pairs": sum(check["pairs"] for check in checks.values()),
        "unexpected": {
            f"round {number}: {task}": found
            for number, check in checks.items()
            for task, found in check["unexpected"].items()
        },
        "problems": {
            f"round {number}: {run}": found
            for number, check in checks.items()
            for run, found in check["problems"].items()
        },
        "kit_only_fields": sorted(set().union(*(c["kit_only_fields"] for c in checks.values()))),
    }


def build_results(root: Path) -> dict:
    dirs = rounds.round_dirs(root)
    return {
        "about": "Rebuilt from committed data by `python -m repopilot_eval final-report`.",
        "protocol": protocol_summary(),
        "tasks": task_summary(root),
        "records": record_summary(root),
        "bugfix": {name: bugfix_summary(root, rel) for name, rel in RUN_SETS.items()}
        | {"rounds": rounds.rounds_summary(root, dirs)},
        "equivalence": {
            name: {"source": rel.as_posix(), **equivalence(root / rel)}
            for name, rel in RUN_SETS.items()
        }
        | {"rounds": rounds_equivalence(root, dirs)},
        "retrieval": retrieval_summary(root),
        "smoke": smoke_summary(root),
    }


def _test_rows(block: dict) -> list[dict]:
    """The follow-up's tests as rows, one schema for all: a pre-registered H1 and H2, the
    descriptive metrics, and the post-hoc grader-only count."""

    def row(measure, kit, vanilla, out_of, result, *, tested, pre_registered=True) -> dict:
        return {
            "measure": measure,
            "kit": kit,
            "vanilla": vanilla,
            "out_of": out_of,
            "median_difference": result["median_difference"],
            "kit_higher": result["kit_higher"],
            "kit_lower": result["kit_lower"],
            "tasks": len(block["tasks"]),
            "p": result["p"] if tested else None,
            "p_holm": result.get("p_holm") if tested else None,
            "pre_registered": pre_registered,
        }

    h1, h2, medians = block["h1"], block["h2"], block["medians"]
    grader = block["post_hoc"]["grader_only"]
    rows = [
        row(
            "resolved", h1["totals"]["kit"], h1["totals"]["vanilla"], h1["out_of"], h1, tested=True
        ),
        row(
            "resolved_grader_only",
            grader["totals"]["kit"],
            grader["totals"]["vanilla"],
            grader["out_of"],
            grader,
            tested=True,
            pre_registered=False,
        ),
    ]
    for name in (*rounds.H2_METRICS, *rounds.DESCRIPTIVE):
        result = h2[name]
        tested = name in rounds.H2_METRICS
        rows.append(
            row(name, medians["kit"][name], medians["vanilla"][name], None, result, tested=tested)
        )
    first = h2[rounds.FIRST_EDIT]
    rows.append(
        row(
            rounds.FIRST_EDIT,
            first["totals"]["kit"],
            first["totals"]["vanilla"],
            first["out_of"],
            first,
            tested=True,
        )
    )
    return rows


def share_datasets(results: dict) -> dict[str, list[dict]]:
    """The share page's datasets: plain rows, every value taken from ``results.json``."""
    block = results["bugfix"]["rounds"]
    runs = []
    for row in block["rows"]:
        kit = row["kit"]
        mcp, skills = kit.get("mcp_calls") or {}, kit.get("skills") or {}
        runs.append(
            {
                "task": row["task"].rsplit("-", 1)[-1],
                "arm": row["arm"],
                "round": row["round"],
                "resolved": row["resolved"],
                "graded_resolved": row["grade_resolved"],
                "audit_clean": row["audit_ok"],
                "turns": row["turns"],
                "api_requests": row["api_requests"],
                "tokens": row["total_tokens"],
                "cost_usd": row["cost_usd"],
                "cc_estimate_usd": row["claude_code_estimate_usd"],
                "wall_s": row["wall_time_s"],
                "files_before_first_edit": row["files_read_before_first_edit"],
                "first_edit_in_fix_files": row["first_edit_in_fix_files"],
                "fix_issue_skill": skills.get("repopilot:fix-issue", 0),
                **{tool: mcp.get(tool, 0) for tool in KIT_TOOLS},
                "reviewer": kit.get("reviewer_calls") or 0,
                "session_context": bool(kit.get("session_context")),
            }
        )
    rag = results["retrieval"]
    retrieval = [
        {
            "mode": mode,
            "recall_at_5": scores["recall@5"],
            "mrr_at_10": scores["mrr@10"],
            "hits_at_5": scores["hits@5"],
            "questions": rag["questions"],
            "chosen": mode == rag["chosen"],
        }
        for mode, scores in rag["modes"].items()
    ]
    equivalent = {
        name: check["pairs"] - len(check["unexpected"])
        for name, check in results["equivalence"].items()
    }
    smoke = results["smoke"]
    checks = [
        ("Test runs that ended normally", block["end_states"].get("completed", 0), block["runs"]),
        ("Test runs with a clean audit", block["audits"]["clean"], block["audits"]["runs"]),
        (
            "Test task pairs whose sessions differ only by the kit, in every round",
            equivalent["rounds"],
            results["equivalence"]["rounds"]["pairs"],
        ),
        (
            "Pilot task pairs whose sessions differ only by the kit",
            equivalent["pilot"],
            results["equivalence"]["pilot"]["pairs"],
        ),
        (
            "Isolation smoke runs with every leak closed",
            sum(1 for run in smoke["isolation"] if not run["failures"]),
            len(smoke["isolation"]),
        ),
        (
            "Kit smoke runs that passed (both MCP routes)",
            sum(1 for run in smoke["kit"] if run["passed"]),
            len(smoke["kit"]),
        ),
        (
            "claude plugin eval smoke runs that completed",
            sum(1 for run in smoke["plugin_eval"] if run["exit_code"] == 0),
            len(smoke["plugin_eval"]),
        ),
    ]
    return {
        "test_runs": runs,
        "tests": _test_rows(block),
        "retrieval": retrieval,
        "checks": [{"check": c, "passed": p, "total": t} for c, p, t in checks],
    }


def write_share_datasets(results: dict, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, rows in share_datasets(results).items():
        path = out_dir / f"{name}.json"
        path.write_bytes((json.dumps(rows, indent=2) + "\n").encode("utf-8"))
        paths.append(path)
    return paths


def write_results(root: Path, out_dir: Path | None = None) -> Path:
    out = out_dir or root / RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    path = out / RESULTS_FILE
    text = json.dumps(build_results(root), indent=2, ensure_ascii=False) + "\n"
    path.write_bytes(text.encode("utf-8"))
    return path

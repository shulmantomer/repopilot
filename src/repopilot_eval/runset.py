"""Run sets: which runs to make, in what order, and where a set stands (PROTOCOL section 6).

A run set's manifest (``run-set.json``) is written before its first run. It fixes the tasks,
the arm order, the model, the seed and the versions. Each run's status is saved after it ends,
so a set resumes where it stopped, for example after a usage limit.

An infrastructure error gets one rerun, and only on request (``--rerun TASK ARM``), after its
cause clears (PROTOCOL section 6, step 6).

A round repeats a run set's tasks (``eval/PROTOCOL-rounds.md``). Even rounds reverse the drawn arm
order and odd rounds keep it, so over two new rounds each arm goes first once in every task.
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

ARMS = ("kit", "vanilla")


class RunSetError(ValueError):
    pass


def draw_order(tasks: Sequence[str], seed: int) -> list[tuple[str, str, str]]:
    """(task, first arm, second arm). Each arm goes first in half the tasks, the extra one random.

    For the 9 test tasks and seed 20261010 this is PROTOCOL v1's draw, call for call.
    """
    rng = random.Random(seed)
    extra = rng.choice(["kit", "vanilla"])
    other = "vanilla" if extra == "kit" else "kit"
    firsts = [extra] * ((len(tasks) + 1) // 2) + [other] * (len(tasks) // 2)
    rng.shuffle(firsts)
    return [
        (task, first, "vanilla" if first == "kit" else "kit")
        for task, first in zip(tasks, firsts, strict=True)
    ]


def round_order(tasks: Sequence[str], seed: int, round_number: int) -> list[tuple[str, str, str]]:
    """``draw_order`` for round 1 and every odd round; reversed in each task for even rounds."""
    order = draw_order(tasks, seed)
    if round_number % 2:
        return order
    return [(task, second, first) for task, first, second in order]


@dataclass
class RunSet:
    name: str
    split: str  # "dev" or "test"
    model: str
    tasks: list[str]
    seed: int
    claude_code_version: str
    kit_commit: str
    created: str
    order: list[list[str]]  # [task, first arm, second arm]
    runs: dict[str, dict] = field(default_factory=dict)  # "task/arm" -> status
    kit_trees: dict[str, str] = field(default_factory=dict)  # kit folder -> git tree at the start
    round: int = 1  # manifests from before rounds existed are round 1


def create_runset(
    path: Path,
    *,
    name: str,
    split: str,
    model: str,
    tasks: Sequence[str],
    seed: int,
    claude_code_version: str,
    kit_commit: str,
    kit_trees: dict[str, str] | None = None,
    round_number: int = 1,
) -> RunSet:
    if path.exists():
        raise RunSetError(f"run set {name} already exists: {path}")
    order = [list(row) for row in round_order(list(tasks), seed, round_number)]
    runset = RunSet(
        name=name,
        split=split,
        model=model,
        tasks=list(tasks),
        seed=seed,
        claude_code_version=claude_code_version,
        kit_commit=kit_commit,
        created=datetime.now().isoformat(timespec="seconds"),
        order=order,
        runs={
            f"{task}/{arm}": {"status": "pending", "attempts": 0}
            for task, first, second in order
            for arm in (first, second)
        },
        kit_trees=dict(kit_trees or {}),
        round=round_number,
    )
    save_runset(path, runset)
    return runset


def save_runset(path: Path, runset: RunSet) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(asdict(runset), indent=2) + "\n").encode("utf-8"))
    return path


def load_runset(path: Path) -> RunSet:
    return RunSet(**json.loads(path.read_text(encoding="utf-8")))


def mark(runset: RunSet, task: str, arm: str, *, status: str, **info) -> None:
    run = runset.runs[f"{task}/{arm}"]
    run.update(info, status=status, attempts=run.get("attempts", 0) + 1)


def next_runs(runset: RunSet, rerun: tuple[str, str] | None = None) -> list[tuple[str, str]]:
    """The runs still to make, in order; with ``rerun``, that one infrastructure error only."""
    if rerun is not None:
        key = f"{rerun[0]}/{rerun[1]}"
        run = runset.runs.get(key)
        if run is None:
            raise RunSetError(f"{key} isn't in run set {runset.name}")
        if run["status"] != "infra":
            raise RunSetError(f"{key} is {run['status']}, not an infrastructure error")
        if run.get("attempts", 0) >= 2:
            raise RunSetError(f"{key} has already been rerun once")
        return [rerun]
    return [
        (task, arm)
        for task, first, second in runset.order
        for arm in (first, second)
        if runset.runs[f"{task}/{arm}"]["status"] == "pending"
    ]

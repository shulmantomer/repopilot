"""What PROTOCOL.md pins for test runs, and the checks a test run set must pass.

A test run set may run only when:
- amendment v2 is in force;
- its model is the one v2 names;
- the kit at HEAD is ``kit-v1``'s, and the set began on that kit;
- its tasks are the valid test tasks in id order, with PROTOCOL v1's arm-order seed;
- it is a round the protocols name: round 1 is ``test-haiku``, and a later round must be
  registered in the follow-up (``eval/PROTOCOL-rounds.md``), which must be in force and
  committed before that round runs.

Eval v2's repositories (``eval/PROTOCOL-v2.md``) have their own checks: ``problems_for_v2_runs``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROTOCOL_FILE = Path("eval") / "PROTOCOL.md"
FOLLOW_UP_FILE = Path("eval") / "PROTOCOL-rounds.md"
TEST_SEED = 20261010  # PROTOCOL v1, section 6
KIT_TAG = "kit-v1"
ROUND_ONE = "test-haiku"  # the test run set of PROTOCOL v1 and amendment v2

_HEADING = re.compile(r"^### Amendment v2 \(([^)]*)\)\s*$", re.MULTILINE)
_MODEL = re.compile(r"^2\. \*\*The model:\*\* `([^`]+)`", re.MULTILINE)
_NEXT_HEADING = re.compile(r"^#{2,3} ", re.MULTILINE)
_STATUS = re.compile(r"^- \*\*Status: ([^*]+)\*\*", re.MULTILINE)
_NEW_ROUNDS = re.compile(r"^- \*\*The new rounds:\*\*(.*)$", re.MULTILINE)
_ROUND_NAME = re.compile(rf"`{ROUND_ONE}-r(\d+)`")


@dataclass(frozen=True)
class AmendmentV2:
    in_force: bool
    model: str | None


def amendment_v2(text: str) -> AmendmentV2:
    heading = _HEADING.search(text)
    if heading is None:
        return AmendmentV2(False, None)
    section = text[heading.end() :]
    following = _NEXT_HEADING.search(section)
    section = section[: following.start()] if following else section
    model = _MODEL.search(section)
    return AmendmentV2("DRAFT" not in heading.group(1).upper(), model.group(1) if model else None)


@dataclass(frozen=True)
class FollowUp:
    in_force: bool
    rounds: tuple[int, ...]  # the new rounds it registers, from 2 on


def follow_up(text: str | None) -> FollowUp:
    """The follow-up's status line and the rounds its "The new rounds" line names."""
    if not text:
        return FollowUp(False, ())
    status = _STATUS.search(text)
    words = status.group(1).lower() if status else ""
    line = _NEW_ROUNDS.search(text)
    rounds = tuple(int(n) for n in _ROUND_NAME.findall(line.group(1))) if line else ()
    return FollowUp("in force" in words and "draft" not in words, rounds)


def round_run_set(round_number: int) -> str:
    return ROUND_ONE if round_number == 1 else f"{ROUND_ONE}-r{round_number}"


def problems_for_test_runs(
    *,
    protocol_text: str,
    model: str,
    tasks: Sequence[str],
    seed: int,
    valid_test_tasks: Sequence[str],
    kit_tag_trees: dict[str, str] | None,
    head_trees: dict[str, str],
    runset_trees: dict[str, str],
    run_set: str,
    round_number: int = 1,
    follow_up_text: str | None = None,
    follow_up_committed: bool = False,
) -> list[str]:
    found = []
    v2 = amendment_v2(protocol_text)
    if not v2.in_force:
        found.append("PROTOCOL amendment v2 isn't in force")
    elif v2.model is None:
        found.append("amendment v2 names no model")
    elif model != v2.model:
        found.append(f"the model is {model}, but amendment v2 names {v2.model}")
    if kit_tag_trees is None:
        found.append(f"there is no {KIT_TAG} tag")
    else:
        if head_trees != kit_tag_trees:
            found.append(f"the kit at HEAD isn't {KIT_TAG}'s")
        if runset_trees != kit_tag_trees:
            found.append(f"the run set began on another kit than {KIT_TAG}")
    if list(tasks) != list(valid_test_tasks):
        found.append(f"a test run set runs exactly {', '.join(valid_test_tasks)}, in id order")
    if seed != TEST_SEED:
        found.append(f"a test run set uses PROTOCOL v1's seed {TEST_SEED}, not {seed}")
    if round_number != 1:
        rounds = follow_up(follow_up_text)
        if not rounds.in_force:
            found.append(f"{FOLLOW_UP_FILE.as_posix()} isn't in force")
        elif not follow_up_committed:
            found.append(f"{FOLLOW_UP_FILE.as_posix()} must be committed, unchanged, first")
        elif round_number not in rounds.rounds:
            found.append(f"round {round_number} isn't registered in {FOLLOW_UP_FILE.as_posix()}")
    if run_set != round_run_set(round_number):
        found.append(
            f"round {round_number}'s run set is {round_run_set(round_number)}, not {run_set}"
        )
    return found


# Eval v2 (eval/PROTOCOL-v2.md): astroid, mypy and sympy, on kit-v1.1.
V2_FILE = Path("eval") / "PROTOCOL-v2.md"
V2_MODEL = "claude-haiku-5-5"
V2_KIT_TAG = "kit-v1.1"
V2_SEED = 20261104  # the arm-order draw, PROTOCOL-v2 section 5
V2_ROUNDS = (1, 2, 3)


def v2_run_set(repo: str, round_number: int) -> str:
    return f"{repo}-haiku-r{round_number}"


def v2_in_force(text: str | None) -> bool:
    status = _STATUS.search(text or "")
    words = status.group(1).lower() if status else ""
    return "in force" in words and "draft" not in words


def problems_for_v2_runs(
    *,
    repo: str,
    protocol_text: str | None,
    protocol_committed: bool,
    model: str,
    tasks: Sequence[str],
    seed: int,
    valid_test_tasks: Sequence[str],
    frozen_problems: Sequence[str] | None,
    kit_tag_trees: dict[str, str] | None,
    head_trees: dict[str, str],
    runset_trees: dict[str, str],
    run_set: str,
    round_number: int,
) -> list[str]:
    """What stops an eval v2 test run set; ``frozen_problems`` is None when there's no manifest."""
    found = []
    if not v2_in_force(protocol_text):
        found.append(f"{V2_FILE.as_posix()} isn't in force")
    elif not protocol_committed:
        found.append(f"{V2_FILE.as_posix()} must be committed, unchanged, first")
    if model != V2_MODEL:
        found.append(f"the model is {model}, but PROTOCOL-v2 fixes {V2_MODEL}")
    if kit_tag_trees is None:
        found.append(f"there is no {V2_KIT_TAG} tag")
    else:
        if head_trees != kit_tag_trees:
            found.append(f"the kit at HEAD isn't {V2_KIT_TAG}'s")
        if runset_trees != kit_tag_trees:
            found.append(f"the run set began on another kit than {V2_KIT_TAG}")
    if frozen_problems is None:
        found.append(f"{repo}'s task set isn't frozen (no manifest)")
    elif frozen_problems:
        found.append(f"{repo}'s frozen task set changed: {'; '.join(frozen_problems[:3])}")
    if not valid_test_tasks or list(tasks) != list(valid_test_tasks):
        found.append(f"a test run set runs exactly {', '.join(valid_test_tasks)}, in id order")
    if seed != V2_SEED:
        found.append(f"an eval v2 test run set uses the seed {V2_SEED}, not {seed}")
    if round_number not in V2_ROUNDS:
        found.append(f"PROTOCOL-v2 registers rounds {V2_ROUNDS}, not {round_number}")
    elif run_set != v2_run_set(repo, round_number):
        found.append(
            f"round {round_number}'s run set is {v2_run_set(repo, round_number)}, not {run_set}"
        )
    return found

"""What PROTOCOL.md pins for test runs, and the checks a test run set must pass.

A test run set may run only when:
- amendment v2 is in force;
- its model is the one v2 names;
- the kit at HEAD is ``kit-v1``'s, and the set began on that kit;
- its tasks are the valid test tasks in id order, with PROTOCOL v1's arm-order seed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROTOCOL_FILE = Path("eval") / "PROTOCOL.md"
TEST_SEED = 20261010  # PROTOCOL v1, section 6
KIT_TAG = "kit-v1"

_HEADING = re.compile(r"^### Amendment v2 \(([^)]*)\)\s*$", re.MULTILINE)
_MODEL = re.compile(r"^2\. \*\*The model:\*\* `([^`]+)`", re.MULTILINE)
_NEXT_HEADING = re.compile(r"^#{2,3} ", re.MULTILINE)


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
    return found

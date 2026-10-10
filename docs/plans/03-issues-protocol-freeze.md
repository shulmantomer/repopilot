> **Status:** approved by Tomer on 2026-10-10. Written in plan mode and copied here verbatim.

# Block 3: issue texts, leak check, PROTOCOL.md and the tasks-v1 freeze

## Context
Block 2 produced 14 validated tasks: 9 of 10 test tasks and 4 of 4 dev tasks are valid. The tasks still lack what an agent will actually read, which is an issue text. Block 3:
1. writes those texts;
2. proves mechanically that they don't leak the fix;
3. pre-registers how the eval will be run and analysed (`eval/PROTOCOL.md`);
4. freezes the task set as `tasks-v1`, so nothing can be tuned after results are seen.

Tomer's confirmations from the end of Block 2 are recorded first: skipped hidden tests are neutral, a regression in external tests invalidates a task, reverting test-file edits is the grading policy, and coverage 7.16.2 is approved.

**What I checked for this plan (read-only):**
- each task's hidden tests and real fix;
- the linked GitHub issues (#155, #157, #222, #250, #374, #383);
- how netaddr declares its public names: an explicit `__all__` in 2024 bases, only `from … import` lines in 2020 bases.

## 1. Issue texts
**Format.** Each task gets `eval/tasks/<id>/issue.md`, written in a reporter's voice:
- a title;
- 1–3 sentences on the problem;
- **Reproduce:** one Python block that uses netaddr's public API;
- **Actual behaviour:** taken from really running the reproduction at the base commit;
- **Expected behaviour:** the precise contract.

**Rules:**
- **Allowed:** what a user sees and needs. That means public API names, inputs and the observed output or traceback summary.
- **Not allowed:**
  - files, internal functions or constants, the fix approach or "why";
  - commit, PR or issue numbers, links, version numbers;
  - hidden test names, or verbatim hidden-test lines;
  - text copied from commits, PRs or the original issues.
- **Examples:** where possible they differ from the hidden test's inputs. For instance, d02 uses a different IPv6 network than the hidden test.
- **Spec-risk tasks** state the expected contract exactly (the rightmost column below) and get `specified: true` only when the hidden tests follow from the text alone. A task that can't be specified without giving the fix away gets `specified: false` and is excluded from reported results (ADR-004).

| Task | Bug (user's view) | Spec risk | What "Expected" must state |
|---|---|---|---|
| t02 | `valid_ipv4('')` and `valid_ipv6('')` raise `AddrFormatError` | medium | both **return `False`** for `''` and must not raise |
| t03 | `EUI(eui, dialect=…)` keeps the old object's dialect | low | the copy uses the given dialect |
| t04 | `IPNetwork` in an `IPRange` that covers it exactly returns `False` | low | membership is true when the range covers the whole network |
| t05 | `IPNetwork` slicing differs from list slicing for some start/stop/step values | low | `list(net[a:b:c]) == list(net)[a:b:c]` for any slice, returning a generator as now |
| t06 | `netaddr.fbsocket.inet_pton` raises `ValueError` | **high** | **`OSError`** for an invalid address string, **`TypeError`** for a non-str argument, like `socket.inet_pton` |
| t07 | `valid_ipv4(<non-str>)` doesn't raise | **high** | **`TypeError`** for any non-str argument (list, tuple, dict, bool, int) |
| t08 | `IPNetwork(IPNetwork('…/24'), flags=NOHOST)` keeps host bits | low | host bits are cleared, as with a string input |
| t09 | `IPAddress('<ipv6>', flags=ZEROFILL)` raises | medium | IPv6 parses (`ZEROFILL` is ignored for IPv6), **and** the IPv4 parser (`netaddr.strategy.ipv4.str_to_int`) rejects IPv6 text with `AddrFormatError` even with `ZEROFILL`, because the second hidden test calls it |
| t10 | partial IPv4 networks like `'10/8'` stopped parsing | **high** | a new keyword **`expand=True`** on `IPNetwork` restores expansion (`'10/8'` → `10.0.0.0/8`, also two and three octets); **the default stays strict** (`AddrFormatError`) |

The dev tasks get the same treatment:
- **d01:** `spanning_cidr` with a mix of strings and `IPAddress` objects.
- **d02:** `IPNetwork('::1/128').is_loopback()`.
- **d03:** RFC 6164 for IPv6 /127 and /128 networks.
- **d04:** an invalid `flags` value must raise `ValueError`.

**Verified reproductions.** `python -m repopilot_eval check-repro` runs each issue's Python block, offline with a 60 s limit, at the base and with the real fix, each in an isolated checkout. It stores both outputs in `repro.json`, sanitized.
- **Automated rule:** the two outputs must differ, so the reproduction really shows the bug.
- **Manual check:** "Actual behaviour" must match the base output.
- **Why:** issue texts state only behaviour we have actually observed.

## 2. Leak check (`src/repopilot_eval/leaklint.py`, tests first)
`python -m repopilot_eval lint` compares each `issue.md` against the task's own solution material, read from the mirror:
- the base and fix versions of each changed source file;
- `gold.patch`, `test.patch`, the fix SHA and the fix commit's subject.

**Errors, which cannot be waived:**
- E1: a base or fix SHA, or any hex prefix of 7 or more characters of one;
- E2: a GitHub reference: `#123`, `issue 123`, `PR 123`, `gh-123`, or a `github.com/netaddr` link;
- E3: a verbatim line of the real fix, added or removed, at least 20 characters after whitespace normalisation;
- E4: the fix commit's subject.

**Warnings, which must be fixed or acknowledged in `task.yaml` with a reason:**
- W1 **solution identifiers**:
  - *Which tokens:* Python tokens that the fix adds or removes in code, found by tokenizing the base and fix versions of each file. Comments and docstrings are excluded.
  - *Which ones warn:* names that are "distinctive" (contain `_`, a digit or a capital letter) and not public.
  - *Public* means: netaddr's top-level exports at that base (`__all__`, or the names bound in `netaddr/__init__.py`), their methods, properties and parameters, plus Python keywords and builtins.
  - *Examples:* `IPV6_LOOPBACK`, `other_end` and `prefix_to_netmask` are flagged. `IPNetwork`, `NOHOST`, `dialect`, `is_loopback` and `TypeError` pass.
- W2 new string literals of at least 8 characters that the fix adds, such as new error messages. Removed literals are symptoms a user sees, so they're allowed.
- W3 file and module references: the paths, basenames and dotted module names of the gold and hidden-test files.
- W4 hidden-test function names, and verbatim hidden-test lines of at least 20 characters.

**Info, listed for the reviewer but needing no action:** plain lowercase solution words, such as `expand` or `step`.

**Acknowledgements.** Each warning has a stable key (for example `solution-identifier:str_to_int`). Acknowledgements live in `task.yaml` under `issue_review.acknowledged: [{finding, reason}]`. Expected ones are few and Tomer must approve each:
- t06: `netaddr.fbsocket`, the subject of the bug;
- t09: `str_to_int`, because the hidden test calls it;
- t10: possibly `expand` (only info-level).

**Unit tests, written before the code:**
- each error and warning kind fires, with case-insensitive SHA prefixes and each GitHub reference form;
- docstrings and comments never produce W1;
- removed literals are allowed;
- public names come from both `__all__` and from-import styles;
- acknowledged keys are suppressed while unacknowledged ones remain;
- an end-to-end lint runs on the calc fixture task.

## 3. Review workflow
1. Write all 13 issue texts, then run `check-repro` and `lint` until there are no errors and every warning is either fixed or proposed for acknowledgement.
2. Generate `eval/tasks/REVIEW.md`, one section per task:
   - the issue text;
   - what the hidden tests check (FAIL_TO_PASS ids, one line of explanation);
   - the base and fix reproduction outputs;
   - lint findings and the proposed acknowledgements.
3. **Tomer reviews the 9 test tasks**, which is required. Dev tasks are in the same sheet for optional comments; their gate is lint plus reproduction.
4. Tomer approves, or sends edits; Claude applies them and re-lints.
5. Only after his approval does Claude set `specified`, `issue_review.reviewed_by: Tomer Shulman` and `reviewed_on`. His approval message goes into the DEVLOG verbatim.

**Schema change before the freeze** (still v1, nothing published yet):
- `issue` (text) becomes `issue_file: issue.md`;
- a new `issue_review: {acknowledged, reviewed_by, reviewed_on}`;
- `specified` is kept;
- `test_task.py` is updated.

## 4. `eval/PROTOCOL.md` (pre-registration v1)
1. **Question and hypotheses.**
   - H1: the kit raises the resolved count.
   - H2: the kit improves process metrics.
   - Both are reported with per-task outcomes and effect sizes; no significance claims at n=9.
2. **Task set:** `tasks-v1`, with the manifest hash. 9 test tasks (t02–t10) produce results; t01 is excluded, with the reason; the 4 dev tasks are for the pilot and kit iteration only. Selection rules: ADR-004 and ADR-008.
3. **Arms.** Vanilla and kit get the identical prompt and identical flags and environment (ADR-001, ADR-005, ADR-007). They differ only by `--plugin-dir` and the kit's MCP config.
4. **Prompt template**, fixed now, identical in both arms, with no kit hints: a short instruction followed by the issue text.
5. **Fixed parameters:**
   - set now: a 15-minute wall-clock limit, a max-turns cap, a pinned effort level, the grader, and a 60 s per-run test limit;
   - **recorded in v2 before any test-task run:** the Claude Code version, the model (chosen from the Phase 2 dev pilot only; rule stated in v1), and the exact isolation command (ADR-005).
6. **Run procedure:**
   - one run per arm per task, because of the Pro budget;
   - the order of arms per task is randomized with a fixed, recorded seed, interleaved;
   - an infrastructure error (auth, rate limit, crash before the first tool call) gets one rerun;
   - an audit violation (a read or write outside the workspace, a network attempt) is reported, and the run counts as unresolved.
7. **Metrics:**
   - primary: resolved, from the grader;
   - secondary: turns, tokens, estimated cost, wall time, tool calls, files read before the first edit, whether the first edit touched a file the real fix touches, and kit usage (MCP calls, skill invocations).
8. **Analysis:**
   - the per-task table for both arms;
   - resolved counts per arm;
   - a paired breakdown: both arms, kit only, vanilla only, neither;
   - medians and per-task deltas for secondary metrics.
9. **Threats to validity:** contamination (netaddr is likely in training data), n=9, a single platform (Windows), and that spec-risk issues carry more hints.
10. **Amendments.** Any change after the freeze needs a dated amendment and an ADR, made before results are seen. `tasks-v1` itself never moves; a changed task set gets a new tag.

## 5. Freeze to `tasks-v1`
1. `python -m repopilot_eval freeze` checks the preconditions:
   - every test task is valid, or excluded with a reason;
   - every valid task has an `issue.md`, zero lint errors, every warning acknowledged, and a reproduction that passes;
   - test tasks also need `specified: true` and Tomer's `reviewed_by`.
2. It writes `eval/tasks/MANIFEST.sha256`: a `sha256  path` line for every file under `eval/tasks/`, plus `eval/candidates.yaml` and `eval/envs/netaddr-requirements.txt`, sorted with POSIX paths.
3. It prints the manifest's own hash.
4. A new test, `tests/test_frozen_tasks.py`, recomputes the hashes whenever the manifest exists, so CI fails on any later edit to a frozen file.
5. Commit, then an annotated tag `tasks-v1` whose message carries the manifest hash. Tagger and committer are Tomer.
6. Record the hash in the DEVLOG.

## Implementation order (about 2–2.5 h, plus Tomer's review)
1. Copy this plan to `docs/plans/03-issues-protocol-freeze.md`.
2. Write the DEVLOG entry, starting with Tomer's confirmations (verbatim).
3. Tests first, then code:
   - the `task.py` schema change;
   - `leaklint.py`;
   - `check-repro`;
   - `freeze` and the manifest test;
   - the CLI commands `lint`, `check-repro` and `freeze`.
4. Write 13 `issue.md` files, run `check-repro` and `lint` until clean, and generate `REVIEW.md`.
5. **Stop for Tomer's review.**
6. After approval: record the reviews, write `PROTOCOL.md` v1, freeze, commit, tag.

## Verification
- `.venv\Scripts\pytest.exe` passes, including the leak-check, reproduction-check, freeze and manifest tests, and ruff is clean.
- `lint` reports 0 errors and 0 unacknowledged warnings. `check-repro` passes for all 13 valid tasks (the base and fix outputs differ).
- `freeze` succeeds, and the manifest test is green.
- A deliberate one-byte edit to any frozen file makes the manifest test fail. I'll show this once, then revert.
- `git tag -v` isn't applicable (unsigned), so `git show tasks-v1` shows the message, the hash and Tomer as tagger.

## What I'm unsure about
- **The leak check is a heuristic.** "Distinctive" names and the public-API derivation are approximations, so false positives and misses are possible. Human review stays the final gate.
- **Some issue texts have to give partial hints.** t06 has to name `netaddr.fbsocket`, t09 has to mention `str_to_int`, t10 has to name `expand`. These hints are unavoidable for a fair task. They're acknowledged, and the threats section says spec-risk tasks may be easier.
- **Reproduction outputs may contain paths.** Tracebacks would put checkout paths in `repro.json`, so the reproductions print short results or exception types, and everything is sanitized anyway.

## After Block 3
Block 4, the isolation smoke test, is the remaining Phase 1 block. It makes about 10 Haiku calls and has its own plan; per CLAUDE.md it starts only with Tomer's explicit OK for agent runs.

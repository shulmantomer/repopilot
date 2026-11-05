# Bug-fix eval protocol v2: larger repositories (pre-registration)

- **Status: in force from 2026-11-04, before any eval v2 run.** Tomer approved it on
  2026-11-04. The runner refuses an eval v2 test run unless this file is committed and
  unchanged.
- **Extends** [PROTOCOL.md](PROTOCOL.md), version 1 and amendment v2, and its follow-up
  [PROTOCOL-rounds.md](PROTOCOL-rounds.md). Everything this document doesn't change stays as it
  is there. The reasons are in ADR-020 and ADR-021, and the plans are
  `docs/plans/10-eval-v2-size-ladder.md` and `docs/plans/11-kit-v1.1.md`.
- **What was seen before writing it:**
  - every netaddr run of eval v1 and its analysis;
  - astroid's task validation and its six drawn tasks' issue texts, which Tomer reviewed on
    2026-11-04 and marked all specified (t07 with its spec risk);
  - the kit's speed on the four repositories' HEADs.
  - No eval v2 agent run has been made.

## 1. Question and hypotheses
Does the RepoPilot kit help Claude Code fix real bugs, and does that change with the size of the
repository? Eval v1 found the kit costlier on netaddr (7k source lines) and couldn't separate
its effect on resolution. Eval v2 repeats the comparison on three larger repositories:

| Rung | Repository | Source lines at HEAD (2026-11-03) |
|---|---|---|
| 1 | astroid | 31k |
| 2 | mypy | 116k |
| 3 | sympy | 528k |

- **H1 (resolution):** with the kit, Claude Code resolves more runs, pooled over the 18 test
  tasks.
- **H2 (cost and aim):** with the kit, runs differ in turns, tokens, cost at list prices, files
  read before the first edit, and how often the first edit is in a file the real fix changes.
  The direction is not presumed: v1 found the kit costlier.
- **H3 (size, the new question):** the kit's effect grows with the repository's size. On the
  rungs ordered by size:
  - **H3a:** its cost ratio falls;
  - **H3b:** its resolution gain rises.

## 2. Tasks
- **Selection, the same for every rung** (the rules in `eval/candidates-astroid.yaml`):
  - **The window:** a fix authored on or after 2026-07-01, because the model's training data
    cutoff is June 2026. It is on the default branch's first-parent line and has exactly one
    parent.
  - **The fix:** it touches 1–3 source files and at least one test file, and its subject names a
    bug.
  - **Exclusions:** fixes authored before the window, and fixes that aren't a user-facing bug or
    mix several, each with its reason in the candidates file.
  - **Dev and test pools:** fixes authored in July 2026 are dev tasks; those from 2026-08-01 on
    are the test pool.
  - **The draw:** the test pool is built and validated, then the six test tasks are drawn with
    `random.Random(20261103).sample(sorted(valid test-pool ids), 6)`. Only the drawn tasks get
    issue texts.
  - **Issue texts** follow v1 (ADR-009): behaviour only, a reproduction verified at the base and
    with the fix, the leak check, and Tomer's review.
- **astroid** (`eval/tasks-astroid/`):
  - Built and drawn on 2026-11-03: test tasks t04, t05, t06, t07, t11 and t19, and dev task d01.
  - Frozen on 2026-11-04 under the annotated tag `tasks-v2-astroid`:
    [tasks-astroid/MANIFEST.sha256](tasks-astroid/MANIFEST.sha256), SHA-256
    `421130ce3d82b10d365712a6ef8b5805fa62ac7e6545d657f62295327a45f1ee`.
  - The 12 valid tasks the draw didn't pick, and the unused dev tasks, are listed under
    `not_drawn` in `eval/candidates-astroid.yaml`. They stay in the frozen set as the draw's
    record and are never run.
- **mypy and sympy:**
  - They are built after astroid's runs, under the same rules, from the fixes merged up to
    their build date. Each rung is frozen under `tasks-v2-<repo>` before its first test run.
  - **mypy's hidden tests are mostly `*.test` data files.** The grader runs them by pytest node
    id, derived the same way the kit's `related_tests` does (ADR-021). That mapping is tested
    before mypy's tasks are validated.

## 3. What stays fixed
- **The agent:** Claude Code 2.1.283, pinned, and the model `claude-haiku-5-5`.
- **From amendment v2:**
  - the command line, the environment allowlist and the settings;
  - the effort `medium`;
  - the limits: 15 minutes and 50 turns;
  - the audit, the metrics and the cost at list prices;
  - one rerun for an infrastructure error, after its cause clears.
- **The kit:** the annotated tag `kit-v1.1` (ADR-021), with its trees recorded in section 8 when
  it's tagged. All three rungs run on it. netaddr's v1 results stay on `kit-v1`.
- **The agent's Python per rung:** `.venv-agent-<repo>`, with the rung's pinned requirements
  (`eval/envs/<repo>-requirements.txt`), no pip, and the network guard.

## 4. Grading (changed from v1)
- **The rung's pinned environment** `.venv-<repo>`, with the target imported from the checkout.
- **Only the hidden test files are collected** (`test_scope: hidden_files`), with a hard limit
  of 300 s per test run. The full suites of these repositories take too long to run six times
  per task.
- **So PASS_TO_PASS is the tests in the hidden files** that pass both before and after the
  real fix. A patch that breaks a test elsewhere can still resolve, which v1's full-suite
  grading caught.
- **Everything else is v1's grader:** the patch is applied, test and protected-file changes are
  discarded, the hidden tests are added, and resolved means every FAIL_TO_PASS and PASS_TO_PASS
  test passes.
- **Each task's grader controls** (gold, empty, cheat, wrong) pass before it can be frozen.

## 5. Runs
- **Order of the rungs:** astroid's three rounds, then mypy's, then sympy's.
- **Run sets:** `<repo>-haiku-r1`, `<repo>-haiku-r2` and `<repo>-haiku-r3`, each with the
  rung's six test tasks.
- **Within a round:** tasks run in id order, and the two arms of a task run back to back.
- **The arm order:**
  - Round 1's order is `runset.draw_order(tasks, 20261104)`: each arm goes first in three of the
    six tasks.
  - Round 2 reverses it in every task, and round 3 repeats it, as in `PROTOCOL-rounds.md`.
- **Before a rung's test runs:** one kit smoke test on its dev task, after Tomer's OK. It is
  never reported with test results.
- **The budget:** 36 test runs per rung, 108 in all.
- **No stopping rule.** No run, round or rung is added, dropped or rerun because of its results.
  If the usage quota ends the eval early, the complete rounds are reported as such.

## 6. Analysis
Tasks are the units, with 3 runs per arm each. Each run's latest attempt counts, and a missing
run is listed, never filled in.

1. **Per rung, when its rounds are done:** the same tables and tests as `PROTOCOL-rounds.md`
   section 4, for its six tasks.
   - A sign-flip test over 6 tasks can't go below p = 2/64, so the rung tables are descriptive.
   - They can be shared as soon as the rung is done.
2. **H1, pooled over the 18 tasks:**
   - each task's resolved count per arm, out of 3, and the difference (kit minus vanilla);
   - an exact two-sided sign-flip test over the 2^18 sign assignments. H1 holds *in this
     sample* when the kit's total is higher, and is statistically detectable only if p < 0.05.
3. **H2, pooled:**
   - **the five metrics** of `PROTOCOL-rounds.md` section 4.2, per task and arm over its 3
     runs;
   - for each metric, the median per-task difference and the same exact sign-flip test;
   - p adjusted by Holm's method across the five.
4. **H3, across the rungs:**
   - **H3a's value per task:** the cost ratio, as log(median total tokens with the kit /
     median without).
   - **H3b's value per task:** the resolved difference out of 3.
   - **The test:** the Jonckheere–Terpstra statistic over the rungs ordered by size, one-sided
     (H3a: falling; H3b: rising).
     - p is estimated from 200,000 random reassignments of the 18 tasks to the three rungs, six
       per rung, with seed 20261104.
     - Holm's method adjusts across H3a and H3b.
   - **Reported alongside, not in the test:** netaddr (eval v1, `kit-v1`, full-suite
     grading) as a fourth, smaller point.
5. **Checks on every run:**
   - the audit;
   - the pinned version and model;
   - the arm-equivalence check of each task's two runs in each round;
   - the kit's trees, which must be `kit-v1.1`'s.

## 7. Threats to validity
- **Size isn't the only difference between the rungs.** Each repository has its own domain,
  code style and test style; mypy's tests are mostly data files. With three rungs, H3 can show
  a trend consistent with size, not prove that size causes it.
- **Narrower grading.** PASS_TO_PASS covers only the hidden files (section 4).
- **Small samples.** Six tasks per rung, three runs per arm.
- **Easy tasks.** Many astroid fixes are crash fixes with a one-file change, and haiku resolved
  every netaddr dev task. Resolution may sit at a ceiling, as in v1.
- **Who wrote the issues and the kit.**
  - Claude wrote the issue texts knowing the real fixes; the leak check and Tomer's review limit
    hints but can't rule them out.
  - kit-v1.1 was built knowing the three repositories, from their HEADs only: no test task's
    files, symbols or issues were used, and its tool outputs are identical to `kit-v1`'s
    except for mypy's cases.
- **One platform.** Windows 10 and Python 3.12. Some tests (for example mypyc's C builds)
  can't run here, and tasks that need them fail validation.

## 8. Changes after this document is in force
- **Before a rung's first test run,** that rung's parts can change only by a dated amendment
  below, with an ADR.
- **Once a rung's results have been seen,** a change for a later rung must say what was seen.
  H3 is then reported as exploratory.
### Amendment 1 (2026-11-05): mypy's per-run limit and its frozen task set
**In force from 2026-11-05, approved by Tomer before mypy's first run.**
- **What had been seen:** all 36 astroid runs and their analysis
  (`eval/runs/astroid-summary.json`).
  - **Nothing in them motivates this amendment.** The limit was set on 2026-11-05 when mypy's
    candidates file was written, before mypy's validation.
  - **This is recorded now** because section 4 fixes 300 s.
- **The change:** mypy's graded test runs have a hard limit of **900 s**, not 300 s.
  - **Why:** each hidden data file is collected whole, and one holds about 1,000 cases.
  - **Its effect on the pool:**
    - one test-pool task, t12 (6 data files, 592 s per run), is valid only because of it;
    - t12 wasn't drawn;
    - t03 failed validation by hanging past 900 s.
  - **Its effect on grading:** the six drawn tasks' runs took at most 70 s in validation, so
    the limit shouldn't bind on them.
- **Data-driven grading, as section 2 planned:**
  - A hidden `*.test` file is run through its suite's node prefix
    (`validate.hidden_selectors`), mapped as the kit's `related_tests` maps it.
  - Unit tests cover it, and validation used it.
- **mypy's frozen task set:**
  - frozen on 2026-11-05 under the annotated tag `tasks-v2-mypy`;
  - [tasks-mypy/MANIFEST.sha256](tasks-mypy/MANIFEST.sha256), SHA-256
    `ba16ae4807e1847b4a4f98757638b3883ef0ac35098d2cf398ad38718ba47cb9`.
  - **The validation:**
    - 20 of 24 test-pool tasks are valid;
    - t03 hung, t07 and t10 didn't reproduce, and t20's cases run only on Python 3.14.
  - **The draw** (seed 20261103): t04, t06, t08, t09, t13 and t22. Tomer reviewed their issues on
    2026-11-05 and marked all specified, t09 with its spec risk (it quotes the new error
    message the hidden test checks).

- **The kit's tag:** the annotated tag `kit-v1.1`, created on 2026-11-04 at commit `5471534d42`.
  - `plugin`: `4dec496d6e`
  - `src/repopilot`: `452389a171`
  - A test run set must run on exactly these trees.

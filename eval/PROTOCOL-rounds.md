# Follow-up protocol: repeated rounds on the test tasks

- **Status: in force from 2026-10-11, before any new run.**
- **Extends** [PROTOCOL.md](PROTOCOL.md), version 1 and amendment v2. Everything this document
  doesn't change stays as it is there. The reasons are in ADR-019.
- **The new rounds:** round 2 as run set `test-haiku-r2`, then round 3 as `test-haiku-r3`.

## 1. Why a follow-up, and what was seen first
- **What was seen.** All 18 runs of `test-haiku`, which becomes round 1, and their analysis. The
  kit resolved 9 of 9 tasks and vanilla 8 of 9, and the kit took more turns, money and time in
  every task.
- **Why more runs.** With one run per task in each arm, the eval can't tell a real difference
  from run-to-run variation. On 2026-10-11 Tomer asked for more runs per arm, and chose two new
  rounds before any of them ran.
- **Why not an amendment.** PROTOCOL section 10 allows amendments only before any test-task
  result is seen. This follow-up was written after round 1, and says so.
- **No stopping rule.** The number of rounds is fixed here. No round is added, dropped or rerun
  because of its results. Only an infrastructure error gets its one rerun (PROTOCOL section 6).

## 2. What stays fixed
- **The tasks:** the 9 valid test tasks of `tasks-v1`, `netaddr-t02` to `netaddr-t10`.
- **The kit:** `kit-v1`, with trees `plugin` `22abc7b346` and `src/repopilot` `6ead016a76`.
- **The agent:** Claude Code 2.1.283, pinned, and the model `claude-haiku-5-5`.
- **Everything in amendment v2, items 1–6:**
  - the command line, the environment and the settings;
  - the limits: 15 minutes, 50 turns, effort `medium`;
  - the grader, the audit and the metrics;
  - the cost at list prices.
- **One rerun for an infrastructure error,** after its cause clears.

## 3. The rounds
| Round | Run set | When |
|---|---|---|
| 1 | `test-haiku` | run on 2026-10-11, under PROTOCOL v1 and amendment v2 |
| 2 | `test-haiku-r2` | after this document is committed |
| 3 | `test-haiku-r3` | after round 2 |

- **Within a round,** tasks run in id order, and the two arms of a task run back to back.
- **The arm order:**
  - Round 1's order is PROTOCOL section 6's draw, with seed 20261010.
  - Round 2 reverses it in every task, and round 3 repeats it.
  - So across the two new rounds, each arm goes first once in every task.
- **The runner** refuses any other test run set. It refuses rounds 2 and 3 unless this document
  is committed and unchanged.

## 4. Analysis
Tasks are the units of analysis, with 3 runs per arm each. Each run's latest attempt counts. A
missing run is listed, never filled in.

1. **H1, resolved.**
   - Resolved runs per arm, out of 27; per task, out of 3.
   - **The per-task difference:** the kit's count minus vanilla's.
   - **The test:** an exact two-sided sign-flip test on the 9 per-task differences.
     - Under the null hypothesis the arm labels don't matter, so each task's difference is as
       likely to have either sign.
     - p is the share of the 512 sign assignments whose summed difference is at least as far
       from zero as the observed sum.
   - **H1 holds *in this sample*** when the kit's total is higher. The difference counts as
     statistically detectable only if p < 0.05.
2. **H2, cost and aim.**
   - **The five metrics:**
     - per task and arm, the median of its 3 runs for turns, total tokens, cost at list prices,
       and files read before the first edit;
     - per task and arm, the count of runs whose first edit is in a file the real fix changes.
   - **For each of the five:**
     - the per-task differences (kit minus vanilla) and their median;
     - the number of tasks the kit is higher on, and lower on;
     - the same sign-flip test, with p adjusted by Holm's method across the five.
   - **A task with no value in an arm,** for example no edit at all, is left out of that metric.
   - **Descriptive only,** without a test:
     - wall time and API requests, summarized the same way;
     - cost and tokens over the rounds in which both arms resolved the task.
3. **Run-to-run variation.**
   - **Outcomes:** the task-and-arm cells whose outcome differs between rounds.
   - **Spread,** for turns, tokens, cost and wall time: each task and arm's relative range (its
     largest run minus its smallest, over its median), and the median of those over the tasks,
     per arm.
   - **Per round:** each arm's resolved count.
   - **Single runs,** for the same four metrics: in how many of the 27 task-round pairs the
     kit's run was higher.
4. **Round 1 is pooled** with rounds 2 and 3. As a check, the same H1 and H2 results are also
   reported for rounds 2 and 3 alone.
5. **The checks** of PROTOCOL v1 and amendment v2 apply to every new run:
   - the audit;
   - the pinned version and model;
   - the arm-equivalence check of each task's two runs in each round.

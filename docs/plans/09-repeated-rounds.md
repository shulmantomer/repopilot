# Repeated rounds on the 9 test tasks: from one run per arm to three

## Context
- **Why.** With one run per task in each arm, the eval can't tell a real difference from
  run-to-run variation. Tomer asked for more runs ("we need to do more iterations for the agents
  and not run it one time for each"). He chose 2 new rounds: 3 runs per arm per task in all,
  which means 36 new runs.
- **His points (2026-10-11):**
  1. run the extra rounds on the 9 test tasks;
  2. update `results.json`, recompute the metrics and redraw the charts;
  3. put the multi-run numbers in the write-up;
  4. in section 9, name two expansions: netaddr's older (pre-2024) bugs, and more repositories
     across different architectures;
  5. rebuild the Word document.
- **More bugs come in a separate, later plan.**
- **Where things stand:**
  - HEAD is `746e99f`, with the write-up framed as a proof of concept.
  - Round 1 is `eval/runs/test-haiku`: 18 runs, kit 9/9 and vanilla 8/9.
  - The kit at HEAD is still `kit-v1`'s (`plugin` `22abc7b346`, `src/repopilot` `6ead016a76`).
  - `claude --version` is 2.1.283, and the last ADR is 018.
- **Measured in round 1:**
  - about 15 minutes end to end, 630 s of agent time;
  - $0.12 at list prices;
  - no usage limit hit.

  So the two new rounds should take about 30 minutes.
- **Found while planning:**
  - PROTOCOL section 5 fixes 1 run per arm.
  - Section 10 allows amendments only "before any test-task result is seen".
  - So the new rounds need a **follow-up protocol**, committed before any new run, that says
    what had been seen when it was written.
  - The runner accepts a test run set only with seed 20261010 and one run per task and arm, so
    it needs a notion of rounds.

## Step 1: pre-register the follow-up, committed before any new run
**`eval/PROTOCOL-rounds.md`:**
- **What was seen first:**
  - all 18 round-1 runs and their analysis;
  - why rounds were added: one run can't measure variation;
  - the count was fixed by Tomer before any new run, and no stopping rule depends on results.
- **Unchanged:** everything in PROTOCOL v1 and amendment v2:
  - `kit-v1`'s trees, Claude Code 2.1.283 and `claude-haiku-5-5`;
  - the command line, the limits, the grader and the metrics;
  - one rerun for an infrastructure error.
- **Rounds:**
  - Round 1 is `test-haiku`. Rounds 2 and 3 are new run sets, `test-haiku-r2` then
    `test-haiku-r3`.
  - Within a round, tasks run in id order and the two arms of a task run back to back.
  - Round 2 reverses round 1's arm order in every task, and round 3 repeats it. Across the new
    rounds, each arm goes first once per task.
- **Analysis.** Tasks are the units, with 3 runs per task and arm.
  - **H1:**
    - resolved runs per arm, out of 27;
    - per-task counts out of 3, and the per-task rate differences;
    - **the test:** an exact two-sided sign-flip permutation test over the 9 per-task
      differences (all 512 sign assignments).
    - H1 holds in this sample if the kit's total is higher. It's statistically detectable only
      if p < 0.05.
  - **H2:**
    - per task and arm, the median of the three runs for turns, total tokens, cost at list
      prices, and files read before the first edit;
    - first edit in a fix file, as a count out of 3;
    - per-task differences, their median, and how many tasks the kit is higher or lower on;
    - the same test, with Holm's adjustment across these 5 metrics.
    - **Descriptive only:** wall time and API requests; cost and tokens over the rounds where
      both arms resolved.
    - A task with no value in an arm is left out of that metric.
  - **Variation:**
    - the task-and-arm cells whose outcome changed across rounds;
    - each metric's relative range (max − min over the median) per task and arm, with its median
      per arm;
    - per round, which arm resolved more;
    - in how many of the 27 task-round pairs the kit was higher.
  - **Round 1 is pooled.** The two new rounds are also reported alone, to check that round 1
    doesn't drive the result.
- **A status line the runner parses:** in force, rounds 2 and 3.

**Also:**
- **ADR-019:**
  - why this is a follow-up, not an amendment;
  - why round 1 is pooled, with the new-rounds-alone check;
  - the order rule, and the choice of test.
- **`docs/plans/09-repeated-rounds.md`:** this plan.

## Step 2: code, tests first
- **`runset.py`:**
  - `RunSet.round`, default 1, so old `run-set.json` files load as round 1;
  - `create_runset(..., round=)` reverses `draw_order`'s arm order in even rounds.
  - **Tests:** round 1 is still PROTOCOL v1's draw, call for call; round 2 is its reverse; round
    3 equals round 1.
- **`protocol.py`:**
  - parse the follow-up's status and rounds.
  - `problems_for_test_runs` gains `round`. Round 1 is checked as today. A round from 2 on also
    needs:
    - the follow-up in force and committed;
    - the round registered;
    - the run set named `test-haiku-r{round}`;
    - round 1's model, `kit-v1` trees, tasks and seed.
  - **Tests:** one for each refusal, including an unregistered round 4 and an uncommitted
    follow-up.
- **`cli.py`:** `eval-run --round N`. **Test:** round 2's dry run shows the reversed order and
  starts nothing.
- **`rounds.py` (new):** `sign_flip_p` (exact, using fractions so ties are exact), `holm`, and
  `rounds_summary`.
  - **Tests:**
    - known values: 9 positive differences give 2/512; one non-zero difference gives 1; all zero
      gives 1;
    - Holm's known cases;
    - a summary over synthetic rounds;
    - round 1 alone matches `bugfix.test`.
- **`analysis.py`:**
  - `results.json` gains `bugfix.rounds`, the follow-up's numbers, each with its sources, plus
    the equivalence check per round.
  - `bugfix.test` stays, as round 1.
- **`charts.py`:**
  - Figure 1 shows k of 3 per task and arm.
  - Figures 2–4 show each run as a small dot and the per-task median as a large one.
  - Figure 5 sums kit calls over the 27 kit runs.
  - The output stays byte-stable, tested as now.
- **`writeup.py`:** the per-task and medians tables come from `bugfix.rounds`.

**Commit Steps 1 and 2 together,** before any run.

## Step 3: the 36 runs
- **Tomer's OK.** His answer asks me to run the 2 new rounds (36 runs), and approving this plan
  confirms it. I start only after the Step 1–2 commit, and after round 2's dry run shows the
  expected order.
- **Round 2, then round 3:**
  - `eval-run --run-set test-haiku-rN --round N --tasks <the 9> --model claude-haiku-5-5
    --allow-agent-runs`;
  - in the background, about 15 minutes each;
  - then `eval-report`.
- **After each round, the checks:**
  - audits;
  - the pinned version and model;
  - the arm-equivalence check;
  - the token-sum test over every saved run.

  If anything unexpected shows up, I stop and report it before any analysis.
- **Infrastructure errors:** the queue stops, and the run gets one rerun once the cause clears
  (`--rerun TASK ARM`). A usage limit means waiting for the reset.
- **Each complete round is committed.**

## Step 4: results, charts and the write-up
- **`final-report`** rebuilds `docs/results/`: `results.json`, the charts and the share datasets.
- **`WRITEUP.md`.** Every number still comes from `results.json`.
  - **Executive summary:**
    - three runs per task in each arm;
    - the trade-off restated with the three-round numbers and their tests;
    - the proof-of-concept paragraph keeps "one repository, 9 bugs".
  - **4.1–4.2:**
    - the runs: round 1 under v1 and v2, rounds 2–3 under the follow-up (ADR-019);
    - the order rule;
    - the checks over all 54 runs.
  - **5.1–5.2:** H1 and H2 over three rounds, with the tests. The t02 case study gains what
    rounds 2 and 3 show.
  - **A new subsection on run-to-run variation:** what a single round would have shown.
  - **5.3–5.5:** tool totals, kit usage and the per-task table, over all rounds.
  - **8:** "N = 1" becomes three runs per arm. It's still 9 tasks and one repository, and the
    test treats tasks as units, so it speaks only about these 9 tasks.
  - **9, as Tomer asked:**
    - **Expand the task suite to netaddr's older bugs (pre-2024):**
      - about 90 commits from 2009–2023 change both code and tests;
      - roughly 15–20 look like bug fixes, beyond the 4 dev tasks;
      - perhaps 5–10 would validate on Python 3.12 on Windows;
      - older fixes are more likely to be in the model's training data;
      - they need a new frozen task set and their own protocol.
    - **Scale to more repositories across different architectures:**
      - generalize the harness, which handles one repository today;
      - start with 2–3 small Python libraries;
      - then larger codebases with different architectures, where the context-window argument
        of 5.3 can be tested;
      - the goal is 30–50 or more bugs.
    - Then the existing items.
  - **Appendix A:** the round commands.
- **README:** the results in brief.
- **The Word document** is rebuilt. If it's open in Word, I ask Tomer to close it. I check every
  changed page in the PDF export.

## Step 5: records and the share page
- **DEVLOG:**
  - Tomer's three messages, verbatim;
  - my answer on more bugs, with the numbers above;
  - what went wrong, and how it was caught.
- **Commit** as Tomer, with no push. Then I send the document.
- **The share page (not on his list).** Without an update it shows round 1 only. I'll update its
  datasets to the three rounds. If that needs more than a data update, I'll ask first.

## Not in this plan
- **More bugs:** the next plan, starting with a validator scan of netaddr's pre-2024 fixes. The
  scan needs no agent runs.
- **Any kit change.** `eval/tasks/` stays frozen.
- **Downloads.**

## What I'm unsure about
- **The usage limit.** One round fit last time, and two back to back probably will, but I can't
  see the remaining quota. If a limit hits, the queue stops cleanly.
- **The ceiling.**
  - Round 1 resolved 17 of 18 runs, so H1 will likely tie on 8 tasks.
  - With t02 alone, the test can't reach p < 0.05.
  - H2 pointed the same way in every task in round 1, so its test may detect a difference.
- **Server-side drift.** The model ID is pinned, but the new rounds run hours after round 1.
  - The order rule balances the arms within the new rounds.
  - The new-rounds-alone check shows whether round 1 differs.

## Verification
- **Checks:** pytest (`-m "not network"`) passes, ruff check and the format check are clean, and
  the hygiene tests pass.
- **Tests:** the new unit tests above, and `final-report`'s byte-for-byte rebuild test.
- **Before any run:** round 2's dry run, with the order reversed and the commands as in v2.
- **After the runs:**
  - 54 runs, with every audit clean;
  - the equivalence check over 27 pairs;
  - in all 62 saved runs, the token sums equal Claude Code's totals.
- **The Word document:** no placeholders, no profile paths, the right authors, and every changed
  page read in the PDF export.

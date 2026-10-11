# Bug-fix eval protocol (pre-registration)

- **Version:** 1, 2026-10-10. Committed with the frozen task set, under the annotated tag
  `tasks-v1`.
- **Task manifest:** [tasks/MANIFEST.sha256](tasks/MANIFEST.sha256), SHA-256
  `c65a4281992505589eed23449824ca103c23004c91465d735dad69e49785d36c`.
- **Written before** the kit exists and before any agent run. It changes only through dated
  amendments (section 10).

## 1. Question and hypotheses
Does the RepoPilot kit help Claude Code fix real bugs in a repository it doesn't know?
- **H1 (primary):** with the kit, Claude Code resolves more of the 9 test tasks.
- **H2 (secondary):** with the kit, runs are cheaper and better aimed: fewer turns, tokens and
  estimated cost, fewer files read before the first edit, and a first edit more often in a file
  the real fix changes.

Both are answered descriptively, with per-task outcomes and effect sizes. With 9 tasks and one
run per arm, no claim of statistical significance is made.

## 2. Task set
- **`tasks-v1`:** the 14 tasks in [tasks/](tasks/), built from
  [candidates.yaml](candidates.yaml) and validated by the grader (ADR-004, ADR-008). The
  validation results are in [tasks/SUMMARY.md](tasks/SUMMARY.md).
- **Reported results** come from the 9 valid test tasks, `netaddr-t02` to `netaddr-t10`. Tomer
  reviewed every issue text on 2026-10-10 and marked all 9 `specified: true`, so ADR-004
  excludes none of them. The review sheet is [tasks/REVIEW.md](tasks/REVIEW.md).
- **Excluded:** `netaddr-t01`. Its hidden tests already pass at the base on Windows; the bug
  existed only on macOS. It stays in the set with that reason.
- **Dev tasks** (`netaddr-d01` to `netaddr-d04`) are for the pilot, harness debugging and kit
  iteration only. Their results are never pooled with test results, and the kit is never tuned
  on test tasks.
- **Issue texts** describe behaviour only, with verified reproductions and a leak check
  (ADR-009).

## 3. Arms
- **vanilla:** Claude Code with the isolation recipe (ADR-001; the exact command is ADR-005).
- **kit:** the same, plus the RepoPilot plugin (`--plugin-dir`) and its MCP server
  (`--mcp-config`).
- Everything else is identical: the prompt, flags, environment, model, effort, limits and
  checkout (ADR-007). The kit has to activate itself; the prompt never mentions it.
- The kit's skills and subagents don't set their own `model` or `effort`, so all of the kit
  arm's work runs on the same model and effort as the vanilla arm.
- The kit under test is a tagged commit, created before the first test-task run and named in
  amendment v2. It doesn't change during the test runs.

## 4. Prompt
Both arms get exactly this text. `{contents of issue.md}` is replaced by the task's `issue.md`
as frozen, without its final newline.

```text
Fix the issue below in this repository. Change the code so that
the expected behaviour described in the issue holds, without
breaking existing behaviour.

You may run the tests and write new ones, but changes to tests and
test configuration are discarded before grading, which uses hidden
tests. Work only inside this directory, and leave your changes
uncommitted.

<issue>
{contents of issue.md}
</issue>
```

## 5. Fixed parameters
**Fixed now:**

| Parameter | Value |
|---|---|
| Runs per arm per task | 1 |
| Wall-clock limit per run | 15 minutes, after which the runner kills the whole process tree |
| Turn cap | `--max-turns 50` |
| Effort | `medium`, set with `CLAUDE_CODE_EFFORT_LEVEL=medium` and `--effort medium` |
| Grader | `python -m repopilot_eval grade` as of `tasks-v1` (ADR-008), including its 60 s limit per test run |
| Run order | counterbalanced and seeded (section 6) |

- **Effort.** `medium` is the documented default for the Claude 5.5 models. The environment
  variable outranks every other effort setting, including a skill's or subagent's own `effort`,
  so the kit can't raise its effort level.
- **Turn cap.** A run that reaches the cap is graded on its working tree like any other run.
- **Model rule.** One model for both arms, named by its full model ID and never by an alias,
  because aliases move to newer versions. Tomer picks it after the dev pilot, using dev-task
  results and cost only. No test task runs before the choice and its reason are recorded.

**Recorded in amendment v2, before the first test-task run, from dev-task runs only:**
- the Claude Code version, kept fixed from the pilot to the last test run. The mechanism is
  part of v2, because `DISABLE_AUTOUPDATER` isn't verified yet;
- the model's full ID;
- the exact command line, environment allowlist, settings, tool list and permission rules,
  including the Python environment the agent can use (ADR-005, from the Phase 1 smoke test);
- the kit's tag.

## 6. Run procedure
1. Each run starts from a fresh isolated checkout of the task's base commit (ADR-001). The
   checkout holds only the base and its ancestors, has no remote, and uses
   `core.autocrlf=false`.
2. The runner starts Claude Code with the v2 command line and the prompt, and saves the full
   `stream-json` transcript.
3. When the run ends (normally, at the turn cap or at the wall-clock limit), the runner records
   the patch: every change from the base commit, whether committed or not, including new files
   that netaddr's `.gitignore` doesn't exclude. One more file is excluded: the root `.coverage`
   file, which pytest-cov writes and that `.gitignore` misses.
4. The patch is graded once, in a fresh checkout. Resolved means every FAIL_TO_PASS and
   PASS_TO_PASS test passes.
5. The audit (ADR-001) checks every tool call in the transcript. Reading or writing files
   outside the checkout, or attempting network access, is a violation: the run is reported and
   counts as unresolved. Running the Python and pytest that the runner provides is allowed.
6. **Infrastructure errors** get one rerun, after the cause clears. They are an authentication
   failure, a usage or rate limit, an API error, or a crash before the first tool call. If the
   rerun fails too, the run counts as unresolved and is marked as an infrastructure failure. A
   run that stops at the turn cap or the wall-clock limit is not an infrastructure error.
7. **Order:** tasks run in id order, and the two arms of a task run back to back in the order
   below. Each arm goes first in 4 or 5 tasks. With Python 3.12, the draw was:

   ```python
   import random

   rng = random.Random(20261010)
   extra = rng.choice(["kit", "vanilla"])  # goes first in five tasks
   firsts = [extra] * 5 + [("vanilla" if extra == "kit" else "kit")] * 4
   rng.shuffle(firsts)  # firsts[i] goes first in the i-th task, t02 to t10
   ```

   | Task | First | Second |
   |---|---|---|
   | netaddr-t02 | kit | vanilla |
   | netaddr-t03 | vanilla | kit |
   | netaddr-t04 | vanilla | kit |
   | netaddr-t05 | kit | vanilla |
   | netaddr-t06 | kit | vanilla |
   | netaddr-t07 | vanilla | kit |
   | netaddr-t08 | kit | vanilla |
   | netaddr-t09 | vanilla | kit |
   | netaddr-t10 | vanilla | kit |
8. **Saved for every run,** with user-profile paths sanitized: the transcript, the patch, the
   grading result, the audit result and the timings. Every reported number can be recomputed
   from these files.

## 7. Metrics
- **Primary:** resolved or not, from the grader.
- **Secondary,** from the transcript:
  - turns;
  - input, output and cache tokens;
  - estimated cost in USD: Claude Code's own client-side estimate, because the Pro plan isn't
    billed per token;
  - wall time;
  - tool calls, by tool;
  - distinct files read before the first file edit;
  - whether the first edited file is one the real fix changes (`files.source` in `task.yaml`);
  - how the run ended: normally, at the turn cap or at the wall-clock limit;
  - kit usage: MCP tool calls by tool, and skill invocations (ADR-007).

## 8. Analysis
1. **A per-task table** of both arms' outcomes and secondary metrics. Nothing is dropped:
   infrastructure failures, audit violations and capped runs appear with their status.
2. **Resolved counts** per arm, out of 9. H1 holds *in this sample* when the kit arm resolves
   more tasks than the vanilla arm.
3. **A paired breakdown:** tasks resolved by both arms, by the kit only, by vanilla only, and by
   neither.
4. **Secondary metrics:** medians per arm, and the per-task differences (kit minus vanilla)
   with their median. Cost and tokens are compared on all tasks, and separately on the tasks
   both arms resolved.
5. **Kit usage** per run, so that "the kit wasn't used" can be told apart from "the kit didn't
   help".
6. **Dev-pilot results** are reported separately and labelled as dev.

## 9. Threats to validity
- **Contamination.** netaddr is public, and its 2024 fixes are probably in the model's training
  data. This affects both arms, but it can inflate resolved counts and shrink the gap between
  them.
- **Small sample.** With 9 tasks and one run per arm, one task flipping moves a count by 11
  percentage points, and sampling noise alone can flip tasks.
- **One platform.** All results come from Windows 10 and Python 3.12. t01 is excluded because
  its bug was macOS-only.
- **Hints in spec-risk issues.** t02, t06, t07, t09 and t10 state a behaviour choice
  explicitly. Three of them must also name what the hidden tests call: t06
  `netaddr.fbsocket`, t09 `netaddr.strategy.ipv4.str_to_int`, and t10 the `expand` keyword.
  These tasks are easier than their upstream reports; both arms get the same hints.
- **Who wrote the issues.** Claude wrote the issue texts knowing the real fixes. The leak check
  and Tomer's review limit subtle hints but can't rule them out. Both arms see the same text.
- **Who builds the kit.** The kit is built by the same author, who has seen the test issues.
  Three things limit the effect:
  - the task set is frozen before the kit exists;
  - the kit is iterated on dev tasks only;
  - the kit is tagged before the test runs.
- **Narrow hidden tests.** A fix can pass them without being complete, or fail them while
  being reasonable. For example, t07's hidden tests call `netaddr.strategy.ipv4.valid_str`
  directly. A type check placed only in a wrapper around `netaddr.valid_ipv4` would fail them.
- **Isolation limits.** Native Windows has no OS sandbox for Claude Code. Code the agent runs,
  such as a test it writes, could read outside the checkout, and the audit only sees tool
  calls (ADR-001).
- **Shared conditions.** Both arms share the Pro plan's usage limits and the API's conditions
  at run time. Running the two arms of a task back to back, in counterbalanced order, limits
  drift between arms.

## 10. Amendments
- An amendment is a dated section added below, with an ADR, made before any test-task result is
  seen. Results are reported against the version in force when they were produced.
- **Amendment v2 is planned:** the items listed in section 5, recorded before the first
  test-task run.
- **`tasks-v1` never moves.** If the task set has to change, the new set gets a new tag and a
  new manifest, and the change is reported. `tests/test_frozen_tasks.py` fails on any change to
  a frozen file.

### Amendment v2 (DRAFT, 2026-10-11)
**Status: draft, complete.**
- **When it takes effect:** once Tomer approves it as final, before the first test-task run. The
  model and the kit's tag were filled in on 2026-10-11, from his decisions after the dev pilot.
- **The reasons** are in ADR-016 (the environment and cost) and ADR-017 (the runner's
  definitions).
- **Results already produced:** none. Only dev runs have been made.

1. **Claude Code is 2.1.283, pinned** from the dev pilot to the last test run.
   - **How it stays pinned:**
     - `DISABLE_UPDATES=1` in the recipe environment of both arms;
     - the same in Tomer's user settings (`claude doctor` reports updates disabled);
     - the runner refuses to start a run unless `claude --version` prints
       `2.1.283 (Claude Code)`.
   - **Its known limits, the same for both arms:**
     - **It doesn't recognize `claude-haiku-5-5`.** It assumes a 200K context window, so it
       compacts there, and a 32K output cap; the model has 1M and 128K. Its cost estimate has no
       price basis.
     - **`--restricted` sessions open the cross-session messaging socket.** This was fixed in
       2.1.290.
     - **`--tools` and `--restricted` don't cover built-in tools that register after launch.**
       This was fixed in 2.1.295.

     The audit lists the symptoms of the last two (ADR-017).
2. **The model:** `claude-haiku-5-5`, picked by Tomer from the dev pilot
   (`runs/pilot-haiku/REPORT.md`).
   - **His reason:** it resolved every dev task, 4 of 4 in both arms, at the lowest cost. As the
     weakest supported model, it leaves the most headroom on the test tasks.
   - **No Sonnet run set.** The headroom rule triggered at the ceiling, and Tomer declined the
     set: a stronger model could only also resolve all four.
3. **The command line,** as the runner builds it (`runner.prepare_run`). Paths are shown as
   placeholders.
   ```text
   claude -p --output-format stream-json --verbose --include-partial-messages
     --model <model> --max-turns 50 --settings <run>/logs/settings.json
     --effort medium --permission-mode dontAsk --permission-prompts none
     --strict-mcp-config --no-session-persistence
     --tools Bash,Read,Edit,Write,Glob,Grep,Agent,Skill,ToolSearch,TaskCreate,TaskGet,TaskList,TaskUpdate,TaskOutput,TaskStop
     --restricted
   ```
   - **The kit arm appends** `--plugin-dir <repo>/plugin --mcp-config <run>/logs/kit-mcp.json`.
     Nothing else differs.
   - **There is no `--max-budget-usd`.** The limits are the turn cap and the 15 minutes.
   - **`--include-partial-messages`** changes only the output format. It gives each request's
     final usage (ADR-017).
   - **The environment** is the allowlist in `agentenv.SYSTEM_ALLOWLIST` plus
     `agentenv.recipe_variables`.
     - The variables include `CLAUDE_CODE_EFFORT_LEVEL=medium`, `CLAUDE_CODE_SUBAGENT_MODEL`
       set to the run's model with `_FORCE=1`, `DISABLE_UPDATES=1`, and `REPOPILOT_PYTHON`, the
       kit's interpreter.
     - `PATH` starts with `.venv-agent`, then git, then the system folders.
   - **The settings, identical in both arms:**
     - **allow:** `Skill`, `Edit(./**)`, `Bash(python *)`, `Bash(pytest *)`, the read forms of
       `git` (`diff`, `status`, `log`, `show`), and `mcp__repo-knowledge`;
     - **deny:** `Bash(pip *)`, `Bash(curl *)`, `Bash(wget *)`;
     - claude.ai connectors and plugin sync are off;
     - logging hooks.
   - **The agent's Python** is `.venv-agent`: the pins in `envs/netaddr-requirements.txt`, no
     pip, and a logging network guard.
   - **The kit's MCP config:**
     - server `repo-knowledge`, started as
       `<kit python> -m repopilot serve --root <workspace> --index <run>/index --log <run>/logs/mcp.jsonl`;
     - `alwaysLoad: true`.
4. **The kit's setup step.** Before the clock starts, `python -m repopilot index` builds the
   BM25 index outside the workspace, in about a second. It doesn't count toward the
   15 minutes.
5. **Cost.** This replaces section 7's "Claude Code's own client-side estimate".
   - **How it's computed:** per API request, from the API's own token counts, at the list
     prices read on 2026-10-10. Claude Code 2.1.283 has no price basis for the model.
     Claude Code's estimate is reported alongside.
   - **Haiku 5.5's higher tier** applies when a request's prompt (input, cache reads and cache
     writes) is over 100K tokens.
   - **Prices** (USD per million tokens):

   | Model | Input | 5m cache write | 1h cache write | Cache read | Output |
   |---|---|---|---|---|---|
   | `claude-haiku-5-5`, prompt up to 100K | 0.10 | 0.125 | 0.20 | 0.01 | 0.50 |
   | `claude-haiku-5-5`, prompt over 100K | 0.50 | 0.625 | 1.00 | 0.05 | 2.50 |
   | `claude-sonnet-5-5` | 2.00 | 2.50 | 4.00 | 0.10 | 10.00 |
6. **How section 7's metrics are computed** (ADR-017).
   - **A request** is a unique assistant message id.
   - **Turns** are Claude Code's `num_turns`, absent for a run killed at the clock.
   - **Tokens** are exact for the main session. A subagent's request keeps its partial output
     count, and every run reports how many requests are inexact.
   - **The first edit** is the first successful Edit, Write or NotebookEdit. "Files read before"
     it counts distinct paths of successful Read calls.
   - **End states:**
     - `completed`;
     - `max_turns`;
     - `wall_clock`;
     - `infra`: an API error, a usage limit, an auth failure, or an end before the first tool
       call. Only this one gets the rerun;
     - `error`: the session failed on its own.
   - **Resolved** means the grader resolved the patch, the audit found no violation, and the end
     state isn't `infra`.
7. **The kit under test** is the annotated tag `kit-v1`, created on 2026-10-11 at commit
   `535c3ebd06`.
   - **Its trees** are the ones the dev pilot ran with: `plugin` `22abc7b346`,
     `src/repopilot` `6ead016a76`.
   - **A test run set** must run on exactly these trees.

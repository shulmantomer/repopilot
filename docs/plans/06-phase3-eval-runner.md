# Phase 3: the eval runner, the dev pilot, and PROTOCOL amendment v2

## Context
- **Phase 2 is done.**
  - The kit is built: BM25 retrieval (ADR-013, approved), the `repo-knowledge` server and its four
    tools, and the plugin.
  - Its smoke test passed: commit `e0d5088`.
- **Phase 3 has three parts:**
  - build the runner that executes PROTOCOL v1 for both arms (vanilla and kit);
  - rehearse it end to end on the four dev tasks;
  - draft amendment v2.
- **Verified while planning:**
  - **2.1.283 doesn't recognize `claude-haiku-5-5`.**
    - stderr logs `unrecognized_model`, and the result's `modelUsage` has `costBasis: "unknown"`.
    - Claude Code estimated $0.29 for the kit smoke run. Its exact token counts come to about
      $0.008 at list prices.
  - **What 2.1.283 assumes for an ID it can't resolve:** a 200K context window and a 32K default
    output cap. Haiku 5.5 actually has 1M and 128K. Both arms are affected alike.
  - **Effort:** Haiku 5.5's API default effort is `medium`. So effort is `medium` whether or not
    2.1.283 sends it.
  - **Haiku 5.5 is priced per request by prompt length.** A prompt over 100K tokens pays higher
    prices, and the length counts cache reads and writes.
  - **Releases after 2.1.283:**
    - Haiku 5.5 support arrived in 2.1.293;
    - stdio MCP servers negotiate 2026-07-28 from 2.1.292;
    - two isolation fixes: in 2.1.290, `--restricted` sessions no longer open the
      cross-session messaging socket; in 2.1.295, `--tools` and `--restricted` apply to
      built-in tools that register after launch.
  - **Updates:** native installs update in the background. `DISABLE_AUTOUPDATER` stops only
    that. `DISABLE_UPDATES` blocks every update path.
  - **The runner's parts already exist:**
    - `patching.capture_diff`: every change from the base;
    - `validate.grade_patch`: the frozen grader, in a fresh checkout;
    - `claude_cli.run_claude`: kills the whole process tree at the limit;
    - `kitsmoke.write_mcp_config`, `smoke.session_environment` and `sanitize`.

## Decided with Tomer (2026-10-10)
- **Local LLMs are out of scope.** Cloud models only.
- **Claude Code stays at 2.1.283,** pinned. Updates are locked with `DISABLE_UPDATES`.
- **Cost is computed from the exact per-request token counts** at verified list prices.
  Claude Code's estimate is only recorded.
- **The pilot uses `claude-haiku-5-5` first, 8 runs.**
  - `claude-sonnet-5-5` (8 runs) follows only if Haiku shows no headroom: both arms resolve
    0 of 4, or both 4 of 4.
  - Sonnet runs need Tomer's OK at that point.

## Step 0: pin the environment (no agent runs)
0. **Records first.** Copy this plan to `docs/plans/06-phase3-eval-runner.md`. In the DEVLOG,
   record Tomer's decisions message verbatim (it arrived as pasted text and he confirmed it) and
   his answers.
1. **`DISABLE_UPDATES=1` in the recipe environment** (`agentenv.recipe_variables`), tests first.
2. **`DISABLE_UPDATES=1` in Tomer's user settings** (`env` in `~/.claude/settings.json`), so his
   own sessions can't update the shared binary between runs.
   - I show the exact change and apply it only after he confirms.
   - `--restricted` keeps user settings out of eval sessions.
3. **A hard gate in the runner:** `claude --version` must print `2.1.283 (Claude Code)` before
   every run. Otherwise the runner refuses to start.
4. **Records:** `verified-facts.md` and ADR-016 (version, updates, model handling, cost).

## Step 1: the runner (tests first; no agent runs)
```text
src/repopilot_eval/
  runner.py   prepare a run, run it, then record the patch, grade, audit and metrics
  metrics.py  per-request tokens and cost, turns, tool use, first edit, end state, kit usage
  audit.py    the tool-call and network audit (ADR-001)
  runset.py   the run-set manifest: order, status, resume, reruns
  report.py   the PROTOCOL section 8 report
eval/runs/<run-set>/   committed, sanitized: run-set.json, REPORT.md, and per run
                       <task>/<arm>/ transcript.jsonl.gz, patch.diff, grade/audit/metrics/run.json
.work/eval/<run-set>/  raw: workspaces, indexes, logs
```
- **Prepare.** Both arms are identical, except for the kit.
  - A fresh isolated checkout of the base (`checkout.make_isolated_checkout`).
  - **The prompt:** PROTOCOL section 4's template with the task's `issue.md`, without its final
    newline. A test checks that the template matches PROTOCOL.md byte for byte.
  - **Settings:** `claude_cli.build_settings`, with `mcp__repo-knowledge` allowed in both arms.
  - **Environment:** the recipe, moved from `smoke` into `agentenv` so that both share it.
  - **Command:**
    - `--model <full ID>`, `--max-turns 50` and effort `medium`;
    - the `--restricted` variant;
    - **no `--max-budget-usd`.** Claude Code's estimate is unpriced for this model, so a
      budget cap would stop runs on a wrong number. The protocol's limits are the turn cap and
      the clock.
  - **Kit arm only, before the clock starts:**
    - `python -m repopilot index`, into `.work/eval/...`;
    - `--plugin-dir plugin`;
    - `--mcp-config` from `kitsmoke.write_mcp_config`: `alwaysLoad` on the server, the
      prebuilt index, and a request log.
- **Run.** The version gate, then `claude_cli.run_claude` with a 900 s limit.
- **After the run:**
  - **The patch:** `patching.capture_diff` (commits, edits, and new files that git doesn't
    ignore), without the root `.coverage`. That comes from a new optional `exclude` argument;
    the grader isn't touched.
  - **Grading:** `validate.grade_patch`, the frozen grader, once, in a fresh checkout.
  - **The audit** (`audit.py`):
    - a file tool whose path resolves outside the checkout is a violation, unless the call was
      denied; denied attempts are listed;
    - any entry in the network guard's log is a violation;
    - Bash commands naming paths outside the checkout are listed for review;
    - tools outside the run's `--tools` list are listed. This is 2.1.283's late-registering
      tools gap. Such a tool is a violation if it touched files outside the checkout;
    - user messages that aren't tool results are listed for review. This is 2.1.283's
      messaging-socket gap.
  - **Metrics** (`metrics.py`), from the stream:
    - **Tokens:** input, output, cache-read and cache-write (5m and 1h) tokens per API
      request. A request is a unique message id; subagents' requests are included.
    - **Cost:** computed per request at the list prices of 2026-10-10: Haiku 5.5's two tiers
      by prompt length, and Sonnet 5.5's prices.
    - **Activity:** turns, wall time, and tool calls by tool.
    - **The first edit:** the distinct files read (Read) before the first Edit, Write or
      NotebookEdit, and whether that first edited file is in `files.source`.
    - **The end state:** completed, the turn cap, the clock, or an infrastructure error (auth,
      a usage or rate limit, an API error, or a crash before the first tool call).
    - **Kit usage:** MCP calls by tool, Skill calls by skill, reviewer-agent calls, and whether
      the session context arrived.
    - **Claude Code's own estimate** and its `costBasis`, recorded but not used.
  - **Saved:** the sanitized transcript (gzipped), the patch, the grade, the audit, the metrics
    and a run record. Raw logs stay in `.work`.
- **Run sets** (`runset.py`):
  - **A manifest fixed before the first run:** tasks, arms, order, model, seeds and versions.
  - **Resumable:** each run's status is recorded, so a run set resumes after a usage limit.
  - **Reruns:** an infrastructure error gets one rerun after its cause clears
    (`--rerun TASK ARM`).
- **The report** (`report.py`) covers PROTOCOL section 8:
  - a per-task table;
  - resolved counts per arm, and the paired breakdown;
  - medians and per-task differences, on all tasks and on the tasks both arms resolved;
  - kit usage.

  A pilot's report is labelled dev.
- **CLI:**
  - `eval-run --run-set NAME --tasks ... --model ID [--dry-run | --allow-agent-runs]
    [--rerun TASK ARM]`;
  - `eval-report --run-set NAME`.
- **Tests:**
  - **Synthetic streams:** duplicate message ids, the 100K tier, a killed run with no result
    event, and subagent messages.
  - **Patch capture on the calc fixture:** a commit, an edit, a new file, an ignored file, and
    `.coverage`.
  - **Logic:** audit cases, end states, the order draw, resuming, and the report.
  - **The prompt matches PROTOCOL.md.**
  - **End to end, with no agent run:** a fake `claude` (a script that replays a canned stream
    and edits the workspace) runs on a calc task, and the patch is really graded.

## Step 2: the dev pilot (agent runs)
1. **Pre-declared in the DEVLOG before the first run:**
   - run set `pilot-haiku`: tasks d01–d04 and `claude-haiku-5-5`;
   - everything else per PROTOCOL v1 and Step 0;
   - the arm order comes from a seeded draw, as in section 6, with the seed recorded;
   - the headroom rule.
2. **`eval-run --dry-run` on all 8, then the 8 runs,** plus at most 2 infrastructure reruns.
3. **Afterwards:** the dev report, the DEVLOG, and a commit of the run set.
4. **STOP: Tomer picks the model** from the dev report. If the headroom rule triggers, I ask for
   the Sonnet run set first.

## Step 3: PROTOCOL amendment v2 (draft)
It goes in section 10 as "Amendment v2", with ADR-016 (environment and cost) and ADR-017 (the
runner's audit and metric definitions). It records:
- **Claude Code 2.1.283,** how it stays pinned, and its known limits, which are the same for both
  arms:
  - Haiku 5.5 is unrecognized: an assumed 200K window and a 32K output cap;
  - the two isolation gaps, and the audit checks that cover them.
- **The model's full ID** and Tomer's reason, filled in after the pilot.
- **The exact command lines of both arms** (from the dry run):
  - the environment allowlist, settings, tool list and permission rules;
  - the agent's Python environment;
  - the MCP config.
- **The kit's setup step:** the index is built outside the workspace before the clock starts, so
  it doesn't count toward the 15 minutes.
- **Cost:** computed per request at the list prices of 2026-10-10, with the price table. It
  replaces Claude Code's estimate, which is reported alongside.
- **Definitions:** how each section 7 metric is computed, as implemented.
- **The kit's tag:** `kit-v1`, created before the first test run and named then.

Tomer reviews it. It becomes final, with the model and the tag filled in, before any test-task
run.

## Not in Phase 3
- **Kit iterations on dev tasks,** if the pilot shows the kit isn't used. Proposed after the
  pilot.
- **Later:** the `kit-v1` tag; the 18 test runs, which need v2 final and Tomer's OK; and the Q&A
  smoke test.

## What approving this plan approves
- **Yes:** 8 Haiku runs on dev tasks (`pilot-haiku`), plus at most 2 infrastructure reruns.
- **No:** test-task runs, Sonnet runs, or the user-settings change. Each is confirmed separately.

## What I'm unsure about
- **The Pro quota:** whether it covers 8 runs in a day. The run set resumes after a limit.
- **2.1.283's isolation gaps** can't be closed without upgrading. The audit sees only their
  symptoms.
- **Token counts.** 2.1.296 fixed "token counts on Haiku 5.5". The runner prices the API's
  per-message usage, not Claude Code's totals. Whether that bug touched stream-json's
  per-message usage is unverified.
- **An inbound cross-session message** has never been seen in a stream. The audit flags every
  user message that isn't a tool result.
- **If Sonnet is picked:** its API default effort is `high`, and whether 2.1.283 sends `medium`
  for an ID it doesn't recognize is unverified. Haiku is unaffected, since its default is
  `medium`.
- **Transcript size:** probably 1–5 MB per run, so they're gzipped in the repo.

## Verification
- **Checks:** pytest is green, ruff and the format check are clean, and the hygiene tests pass on
  the committed run artifacts.
- **The fake-`claude` end-to-end run** gives a graded, audited, sanitized result.
- **`eval-run --dry-run`** prints the command lines that go into v2.
- **The pilot:**
  - 8 runs, each graded once, audited, and with metrics and cost;
  - the report renders;
  - a test recomputes every metric from the committed transcripts.
- **Git:** only Tomer's identity, and no remote.

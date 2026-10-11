---
title: "RepoPilot"
subtitle: "A Claude Code kit that measures whether it helps"
author: "Tomer Shulman"
date: "October 2026"
---

<!--
Source of the Word draft (python -m repopilot_eval writeup). Every result is a double-brace
placeholder (key, then an optional format) into docs/results/results.json. pandoc 1.19 rules:
nested lists and continuation paragraphs are indented 4 spaces, and a wrapped line must not
start with a number and a period, or it becomes a numbered list (a test checks this).
-->

*How this document was made.* Claude Code (Claude Opus 5.5) drafted it from the project's own
records: the development log, the decision records, the approved plans and the committed results.
Every result in it is filled in from `docs/results/results.json`, which is rebuilt from the saved
runs by `python -m repopilot_eval final-report`. Tomer Shulman reviewed and edited it.

# Executive summary

RepoPilot is a kit for Claude Code that a team drops into a repository. It has three parts:

- a repo-knowledge MCP server, which searches code, tests, docs and git history, and finds
  symbols, related tests and conventions;
- a plugin, with three skills, a read-only reviewer agent, a session-context hook and a commit
  guard;
- the evals that test whether the kit helps.

The main eval is a pre-registered comparison on real bug fixes from netaddr, an open-source
Python library. There were {{tasks.valid_test}} test tasks. Each ran once with the kit and once
without it ("vanilla"), and the fix's own hidden tests did the grading.

- **H1, more tasks resolved with the kit: it holds in this sample, by one task.** The kit
  resolved {{bugfix.test.resolved.kit}} of {{tasks.valid_test}}, and vanilla resolved
  only {{bugfix.test.resolved.vanilla}}. The difference is task
  {{bugfix.test.paired.kit_only|tasks}}.
  There, the kit fixed the functions themselves, as the upstream fix did, and vanilla wrapped
  their aliases. The hidden tests check the functions. With one run per arm, a one-task
  difference can't be told apart from chance.
- **H2, cheaper and better aimed with the kit: rejected.** Per task, the kit took a median of
  {{bugfix.test.median_differences.turns|num}} more turns,
  {{bugfix.test.median_differences.total_tokens|k}} more tokens,
  {{bugfix.test.median_differences.cost_usd|usd4}} more money and
  {{bugfix.test.median_differences.wall_time_s|s1}} more time. It cost more in
  {{bugfix.test.kit_higher.cost_usd}} of {{tasks.valid_test}} tasks. Its first edit was in a
  file the real fix changes in {{bugfix.test.first_edit_in_fix_files.kit}} of
  {{tasks.valid_test}} runs, against {{bugfix.test.first_edit_in_fix_files.vanilla}} for
  vanilla.
- **The kit was used in all {{bugfix.test.kit_usage.runs_using_the_kit}} kit runs.** Its extra
  cost is the cost of its workflow, not of being ignored.
- **Retrieval:** on {{retrieval.questions}} golden questions, BM25 found the answer in its top
  five {{retrieval.modes.bm25.hits@5}} times, and hybrid search
  {{retrieval.modes.hybrid.hits@5}} times. BM25 stays the default (ADR-013), because the rule
  set before the run required a mode with embeddings to gain at least two questions.
- **The 18 test runs cost {{bugfix.test.totals.cost_usd.all|usd2}}** at list prices.

Beyond the numbers, the project shows how to evaluate an AI coding tool honestly on a small
budget:

- decisions fixed before any result;
- frozen tasks and a frozen grader;
- isolation and audit checks, and a check that the two arms differ only by the kit;
- numbers that rebuild from saved logs.

It also shows how Claude Code was directed and checked while building all of this.

# 1. The problem and RepoPilot

On a repository it doesn't know, Claude Code works like a new engineer. It rediscovers the
structure, misses the conventions and can't see why the code is the way it is. Teams that adopt
AI coding tools also rarely have evidence that their setup helps. RepoPilot is a kit for the
first problem, and its evals address the second.

**The kit,** tagged `{{protocol.kit_tag}}`:

- **The repo-knowledge MCP server.** It's standard-library Python, over stdio, with four tools:

    - `search`: BM25 over code chunks with exact line ranges, tests, docs, configs, and the
      commits reachable from HEAD;
    - `find_symbol`;
    - `related_tests`;
    - `get_conventions`.

    Every answer cites `path:lines` or a commit.

- **The plugin:**

    - the skills `fix-issue`, `onboard` and `review`;
    - a read-only `reviewer` agent;
    - a SessionStart hook that tells Claude the kit is there;
    - a commit guard that blocks commits containing secrets or failing related tests.

- **The evals:**

    - the bug-fix eval, under a pre-registered protocol;
    - a retrieval eval on a frozen golden set;
    - smoke tests for isolation, the kit and `claude plugin eval`.

# 2. How it was built with Claude Code

I built it on a Windows 10 laptop with no GPU, on a Claude Pro plan. Claude Code
(Claude Opus 5.5, in the desktop app) wrote the code. Tomer set the direction, approved every
plan, and made every decision that shaped the results.

- **Plan mode for every component.** All {{records.plans}} plans were approved by Tomer before
  any code, and copied to `docs/plans/`.
- **Decisions recorded when made:** {{records.adrs}} architecture decision records in
  `docs/decisions.md`.
- **A development log after every work block** (`docs/DEVLOG.md`). Each entry has Tomer's
  prompt verbatim, what Claude did, what went wrong and how it was caught, and what was decided.
- **Verified facts.** Every claim about Claude Code or netaddr that code relied on was first
  checked against its source: the docs, the binary, the repository or a local run. Each is
  recorded in `docs/research/verified-facts.md`.
- **Standing rules in `CLAUDE.md`:**

    - tests first for deterministic code;
    - no agent run without Tomer's explicit OK, because the Pro quota is small;
    - frozen tasks change only with a new ADR;
    - the kit is changed only against dev tasks, and tagged before the test runs;
    - every commit is under Tomer's identity;
    - no user-profile paths in committed files.

- **What Tomer decided:**

    - the project and its constraints;
    - every plan approval;
    - four corrections to the grader's design;
    - the review of every test issue text for leaked hints;
    - the model, BM25 as the default, and PROTOCOL amendment v2;
    - the go-ahead for the test runs;
    - how the results are worded.

- **What Claude Code did:** wrote the code and tests, ran the analysis, drafted the documents,
  and flagged risks and over-claims along the way.

# 3. Prompts and iterations

Six moments shaped the project. Each has Tomer's prompt (verbatim excerpts) and what followed.

**1. Review the draft, don't follow it.** The project started from a draft plan written in an
earlier session. Tomer's first prompt:

> Don't just follow it. Review it critically: what's wrong, risky or missing? Then propose a
> concrete plan for Phase 1 only. Don't write code yet.

The review found that the draft's eval would have leaked information to the agent. For example,
Claude Code loads `CLAUDE.md` from the working folder and its parents, so the project's own
instructions would have reached the agent under test. The draft's only arm check, a diff of the
sessions' init events, couldn't see most of these leaks. The findings became an isolation recipe
(ADR-001, ADR-005), and a smoke test showed the leaks happening without the recipe and blocked
with it.

The same review caught a near-mistake by Claude. It suspected the draft had invented the flag
`--permission-prompts none`, but the CLI reference showed the flag exists.

**2. Corrections to the grader.** On the task builder and grader, Tomer sent four corrections
before approving the plan:

> Fail-fast during validation … Hard Timeout … Strict F2P Flakiness Rule … Network Isolation

All four are part of the frozen grader (ADR-008). Validation then excluded one task: t01's hidden
tests already pass at the base on Windows, because its bug existed only on macOS.

**3. Keeping hints out of the issue texts.**

> ensure issues clearly specify expected behavior (especially for tasks with spec risk like t02)
> without leaking the exact code diff or solution hints

This led to a leak lint that compares each issue text with the fix's tokens. Its first design
missed a solution identifier that appears equally often before and after the fix, so it now
counts every token on a line the fix changes. Tomer reviewed all
{{tasks.issues_reviewed_by_tomer}} test issues before the task set was frozen as `tasks-v1`.

**4. Pinning the environment.** Checks during the Phase 3 planning showed that the pinned Claude
Code didn't recognize the `claude-haiku-5-5` model, so its cost estimate had no price behind it.
Tomer decided:

> Lock down updates using DISABLE_UPDATES … Compute model costs directly from the exact token
> counts rather than relying on Claude Code's unpriced client estimate … Keep the current Claude
> Code 2.1.283 environment pinned.

The runner prices each request at list prices. Claude Code's own estimate came out about
{{bugfix.test.totals.estimate_over_cost|x0}} higher.

**5. The pilot's headroom rule.** The dev pilot's rule was declared before it ran: if both arms
resolve none or all four dev tasks on Haiku, ask about a stronger model. Both resolved all four.
Tomer chose "No Sonnet set": at the ceiling, a stronger model could only also resolve all four.
The test runs used Haiku 5.5.

**6. Checking the story.** After the results, Tomer proposed this wording:

> the kit trades turns and tokens for architectural correctness and regression avoidance

Two parts went beyond the data:

- No run broke an existing test. On t02 it was vanilla's patch that kept the repository's
  existing test passing.
- "Architectural correctness" rested on a single task.

Claude flagged both before writing anything. Tomer chose "Stick to what the data shows", and this
document follows that choice.

# 4. The evaluation

## 4.1 Design, fixed before any result

PROTOCOL v1 was committed with the frozen task set before the kit existed and before any agent
run. It changes only through dated amendments.

- **Tasks.** The project built {{tasks.built}} tasks from netaddr bug-fix commits made after its
  move to `pyproject.toml`. Of these, {{tasks.valid}} are valid: {{tasks.valid_test}} test and
  {{tasks.valid_dev}} dev. Each task has:

    - the fix's parent commit as its base;
    - an issue text that describes symptoms;
    - the fix's hidden tests, split into FAIL_TO_PASS and PASS_TO_PASS.

- **The arms.**

    - **Vanilla:** Claude Code under the isolation recipe.
    - **Kit:** the same, plus `--plugin-dir` and `--mcp-config`.

    The prompt, flags, environment, model and effort are the same in both, and the prompt never
    mentions the kit.

- **The runs:**

    - one run per arm per task;
    - a clock of {{protocol.wall_clock_min}} minutes and a cap of {{protocol.max_turns}} turns;
    - effort `{{protocol.effort}}`;
    - the order of the arms counterbalanced, with the fixed seed {{protocol.seed}};
    - one rerun for an infrastructure error.

- **Grading.** The frozen grader applies the agent's patch to a fresh checkout and restores the
  original test files. Then it adds the hidden tests and runs both groups. A task is resolved
  only if both groups pass.
- **Isolation (ADR-001, ADR-005).** Each session runs with:

    - `--restricted` and an allowlisted environment;
    - `--strict-mcp-config`, and no session persistence;
    - a network guard in the agent's Python.

    Each run is audited afterwards, for tool calls and network attempts.

- **Amendment v2,** approved before the test runs:

    - Claude Code {{protocol.claude_code}} pinned, with updates disabled;
    - the model `{{bugfix.test.model}}` and the kit `{{protocol.kit_tag}}`;
    - cost computed per request at list prices;
    - the metrics' definitions.

## 4.2 Checks on the runs

- **All {{bugfix.test.runs}} test runs ended normally,** with no infrastructure errors and no
  reruns. All {{bugfix.test.audits.clean}} audits are clean.
- **The per-request token sums equal Claude Code's own totals** in every run.
- **The arm-equivalence check.** For each task, the two sessions' init events differ only by the
  kit: the plugin, its skills and reviewer agent, and the MCP server and its tools. That holds for
  {{equivalence.test.pairs}} test pairs and {{equivalence.pilot.pairs}} pilot pairs, with no
  other difference. Every run shows Claude Code {{protocol.claude_code}} and the model
  `{{bugfix.test.model}}`.

# 5. Results

## 5.1 H1: resolved tasks

{{figure:fig-outcomes|Figure 1. Resolved per task and arm. The hidden tests decide.}}

The kit resolved {{bugfix.test.resolved.kit}} of {{tasks.valid_test}} tasks, and vanilla
resolved {{bugfix.test.resolved.vanilla}}. Both arms resolved
{{bugfix.test.paired.both|tasks}}. Only the kit resolved {{bugfix.test.paired.kit_only|tasks}}.

**t02 decides H1.** The issue says that `netaddr.valid_ipv4('')` and `valid_ipv6('')` raise on an
empty string instead of returning `False`. In netaddr, these names are the strategy modules'
`valid_str` functions, re-exported.

- **Vanilla** found the re-export, the `raise` lines, and an existing test that asserts
  `ipv6.valid_str('')` raises. It wrapped the two names in `netaddr/__init__.py`, which keeps
  that test passing. Its fix passed the issue's reproduction and the full suite.
- **The hidden tests** call the strategy functions directly. Those still raise, so vanilla's
  patch fails.
- **The kit run** took the `fix-issue` skill and called `search` and `find_symbol`. It edited the
  two functions, as the upstream fix did, and updated the old test.

The grade stands. This is the "narrow hidden tests" risk the protocol lists in advance, and
vanilla's patch is a defensible reading of the issue. With one run per arm the difference can't
be separated from chance. Had t02 gone the other way, the arms would have tied.

## 5.2 H2: cost and aim

{{table:medians}}

{{figure:fig-turns|Figure 2. Turns per task, with the kit and without.}}

{{figure:fig-cost|Figure 3. Cost per task at list prices.}}

{{figure:fig-wall-time|Figure 4. Wall time per task.}}

The kit took more turns, money and time in every task. H2 is rejected. Its first edit was in a
file the fix changes in {{bugfix.test.first_edit_in_fix_files.kit}} runs, against
{{bugfix.test.first_edit_in_fix_files.vanilla}} for vanilla. That gap is one task, t02 again.

The overhead comes from the workflow. `fix-issue` asks for kit lookups, a test of its own and a
full run of the test suite. On these small, well-specified bugs, vanilla greps, reads, edits and
checks in fewer steps. The grader discards an agent's own tests, so that extra work doesn't
change the outcome.

## 5.3 Kit usage

{{figure:fig-kit-usage|Figure 5. Kit calls in each kit run.}}

Every kit run used the kit, and the session context reached all of them
({{bugfix.test.kit_usage.session_context_runs}}). Usage across the
{{bugfix.test.kit_usage.runs}} kit runs:

| Part of the kit | Runs that used it |
|---|---|
| `find_symbol` | {{bugfix.test.kit_usage.tool_runs.find_symbol}} |
| `fix-issue` skill | {{bugfix.test.kit_usage.skill_runs.repopilot:fix-issue}} |
| `search` | {{bugfix.test.kit_usage.tool_runs.search}} |
| `related_tests` | {{bugfix.test.kit_usage.tool_runs.related_tests}} |
| `get_conventions` | {{bugfix.test.kit_usage.tool_runs.get_conventions}} |
| Reviewer agent | {{bugfix.test.kit_usage.reviewer_runs}} |

## 5.4 Per task

{{table:per-task}}

## 5.5 The dev pilot, reported separately

On the {{tasks.valid_dev}} dev tasks, both arms resolved all four: the kit resolved
{{bugfix.pilot.resolved.kit}} and vanilla {{bugfix.pilot.resolved.vanilla}}. As on the test
tasks, the kit took more turns (a median difference of
{{bugfix.pilot.median_differences.turns|num}}) and more money (a median difference of
{{bugfix.pilot.median_differences.cost_usd|usd4}}). The pilot chose the model and checked the
harness, and its results aren't pooled with the test results.

## 5.6 Retrieval

{{figure:fig-retrieval|Figure 6. Retrieval on the golden set, by mode.}}

{{table:retrieval}}

On the {{retrieval.questions}} golden questions:

- BM25 found the answer in its top five {{retrieval.modes.bm25.hits@5}} times, and hybrid
  search {{retrieval.modes.hybrid.hits@5}} times.
- Dense search ranked answers higher, with an MRR@10 of {{retrieval.modes.dense.mrr@10|f3}}
  against BM25's {{retrieval.modes.bm25.mrr@10|f3}}.

BM25 stays the default (ADR-013). The rule was fixed before any retriever ran: a mode that needs
embeddings has to beat BM25 by at least two questions, and hybrid beat it by one. BM25 also
needs only the standard library, and its index builds in seconds. Embedding the repository on
this CPU took far longer.

## 5.7 Smoke tests

- **Isolation.** Two runs, the second from a plain terminal. Without the recipe, leaks appeared
  in the baseline session. For example, the project's `CLAUDE.md` and Claude Code's auto memory
  reached the agent. With the recipe, every leak was closed.
- **The kit over both MCP routes.** Every check passed:

    - the eval's route, through `--mcp-config`;
    - the plugin's own `.mcp.json`, the route a user gets.

- **`claude plugin eval` on native Windows.** One Q&A case (golden question g10) ran end to end
  with the real server, and both arms answered it.

    It ran on a copy of the plugin, staged with its Python launcher named directly.
    `plugin eval` withholds the `REPOPILOT_PYTHON` variable the kit expects.

# 6. Verifying AI output: a reflection

Claude Code's output was most often wrong where it rested on an assumption that nobody had run
against real data. Unit tests on synthetic inputs passed while sharing the same wrong assumption.
These checks caught the problems:

- **Real data over synthetic tests.**

    - The metrics parser's unit tests passed on synthetic stream-json. On a real transcript it
      counted only a small fraction of the output tokens that the session's own result event
      reported. The cause: `assistant` events carry each message's usage as it was when the
      message started.
    - The fix reads each request's final usage instead (ADR-017). Since then the sums match
      Claude Code's totals in every run.
    - The same pattern happened again: the audit flagged injected skill text as an inbound
      message in the first kit run of the pilot. No synthetic test had included a skill.

- **Primary sources before claims.**

    - Claude nearly "corrected" a correct draft, over the `--permission-prompts none` flag.
    - A docstring claimed fastembed adds the query instruction. Its source code showed it
      doesn't.
    - A recorded "verified fact" said that invoking a skill adds no message. The session behind
      it never invoked a skill, and the fact was corrected.
    - The plan described one task's bug wrongly. The rule that an issue's "Actual behaviour"
      comes from a real run caught it.

- **Checking Claude's own summaries.** Writing up the test runs, Claude claimed that vanilla's
  t02 run never ran the test suite. It had read truncated logs. Printing the full tool results
  showed the suite ran, and the log was corrected before the commit.
- **Checking the story.** The wording "regression avoidance" didn't match the data (section 3,
  item 6).
- **Process slips.**

    - A full test run downloaded an embedding model without approval: a network-marked test
      wasn't excluded by default. The suite now runs with `-m "not network"`.
    - The arm-equivalence check, which the first plan marked "never cut", wasn't built until
      Phase 4. It passed on every run, but it should have run before the results were reported.

- **What made the checking possible:**

    - decisions fixed before results;
    - frozen tasks and a frozen grader, checked by hash;
    - every run's transcript saved and sanitized;
    - metrics recomputed from the transcripts in tests;
    - a human approval before every agent run;
    - a log that records mistakes as well as results.

# 7. Testing strategy

**What's tested** (pytest and ruff, with tests first for deterministic code):

- **Units:**

    - code chunks and their line ranges, and a history index limited to HEAD's ancestors;
    - BM25, RRF and MMR, and the secret scanner and the commit guard's decisions;
    - task validation and the grader's parsing of pytest results;
    - the stream-json metrics, the audit, the run-set logic and the report.

- **Integration:**

    - the MCP server over stdio against a fixture repository: every tool, with citations that
      resolve;
    - the task builder and grader against fixture git repositories;
    - a fake `claude` that replays a recorded stream, edits a workspace, and is graded for real.

- **Data:**

    - the frozen task manifest's hash, and the golden set's;
    - the metrics recomputed from every saved transcript;
    - the arm-equivalence check;
    - `results.json` and the charts rebuilt byte for byte from committed data.

- **Hygiene:** commits only under Tomer's identity, and no user-profile paths in committed files.

**What isn't tested, and why:**

- **Statistical significance:** with {{tasks.valid_test}} tasks and one run per arm, there's no
  test that could show it.
- **Model contamination:** netaddr's fixes are probably in the model's training data. Both arms
  are affected.
- **Other platforms:** every run was on Windows 10.
- **An OS sandbox:** native Windows has none for Claude Code. Code the agent runs could read
  outside the checkout, and the audit only sees tool calls.
- **Every commit path through the guard,** such as aliases and scripts.
- **Large repositories.**
- **The LLM judge for answer quality:** only the smoke test of the Q&A eval ran.
- **CI:** the workflow exists, but the repository is local and the workflow has never run.

**A bug the tests caught: the MMR scale bug.**

- **The bug:** MMR weighs relevance against cosine similarity, but the engine passed it raw RRF
  scores, which are far below 1. So the redundancy term would have swamped relevance.
- **How it was caught:** the test was written first and run against the unscaled version. It
  put a weak candidate second.
- **The fix:** RRF scores are rescaled to the 0–1 range, before any eval ran.

The commit guard had a similar case. In a `git add -A && git commit` command, the hook runs
before `git add`, so scanning only staged changes would miss new files. That case was written as
a test before the guard handled it.

**A bug the tests missed: the output-token undercount** (section 6). Every unit test passed,
because the synthetic streams encoded the same assumption as the parser. Only a real transcript,
compared with the session's own totals, showed it. That comparison is now part of the checks.

# 8. Threats to validity and limitations

- **A small sample.** There are {{tasks.valid_test}} tasks and one run per arm, so one task
  changing outcome moves an arm's count by one ninth.
- **The ceiling.** Of the {{bugfix.test.runs}} runs, {{bugfix.test.resolved_runs}} resolved
  their task, so H1 had little room.
- **Narrow hidden tests.** In t02, and potentially in t07, a reasonable fix in another place
  fails.
- **Contamination,** as above.
- **Who wrote what.**

    - Claude wrote the issue texts knowing the fixes. The leak lint and Tomer's review limit the
      hints, but can't rule them out.
    - The kit was built by the same author, who had seen the test issues. Three things limit
      that: the task set was frozen before the kit existed, the kit was changed against dev
      tasks only, and it was tagged before the test runs.

- **The pinned Claude Code doesn't recognize Haiku 5.5.** It assumes a smaller context window
  and output cap, in both arms alike. Two isolation gaps that later releases fixed are covered
  only by the audit.
- **One model and one platform.** The results may differ with a stronger model, on harder
  tasks, or elsewhere.

# 9. Future work

- **Cut the kit's overhead on simple tasks** (`kit-v2`). For example, a lighter path in
  `fix-issue` when the issue already names the code. It needs new tasks to measure, because the
  test tasks have now been seen.
- **A Python launcher for the plugin that doesn't need `REPOPILOT_PYTHON`.** On Windows,
  `python3` is often only the Microsoft Store alias, and `plugin eval` withholds the variable.
- **The full Q&A eval on `claude plugin eval`,** with the judge checked against Tomer's blind
  grades. The smoke test showed it can run.
- **More tasks, repeated runs, a stronger model on harder tasks, and a current Claude Code.**
- **Publishing the repository** and running CI.

# Appendix A. Rebuilding the results

```text
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m repopilot_eval final-report
.venv\Scripts\python.exe -m repopilot_eval eval-report --run-set test-haiku
.venv\Scripts\pytest.exe -m "not network"
```

- `final-report` rebuilds `docs/results/` (`results.json` and the charts) from the committed
  runs, and reruns the arm-equivalence check.
- `eval-report` rebuilds a run set's report.
- The tests recompute every saved run's metrics from its transcript.
- New agent runs need the pinned Claude Code {{protocol.claude_code}} and, under the project's
  rules, Tomer's OK.

# Appendix B. Repository map

| Path | What's there |
|---|---|
| `src/repopilot/` | The kit's MCP server, indexers and retrieval |
| `plugin/` | The plugin: skills, the reviewer agent, the hooks, `.mcp.json` |
| `src/repopilot_eval/` | The eval harness: task builder, grader, runner, audit, metrics, analysis |
| `eval/tasks/` | The frozen task set (`tasks-v1`) |
| `eval/PROTOCOL.md` | The pre-registered protocol and its amendment |
| `eval/runs/` | Every run: transcript, patch, grade, audit and metrics |
| `eval/rag/` | The golden set and the retrieval results |
| `docs/results/` | `results.json` and the charts in this document |
| `docs/DEVLOG.md`, `docs/decisions.md`, `docs/plans/` | The development log, the decision records, the plans |

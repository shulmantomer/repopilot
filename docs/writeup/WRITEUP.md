---
title: "RepoPilot"
subtitle: "A Claude Code kit, and an evaluation of whether it helps"
author: "Tomer Shulman"
date: "October 2026"
---

<!--
Source of the Word document (python -m repopilot_eval writeup). Every result is a double-brace
placeholder (key, then an optional format) into docs/results/results.json. pandoc 1.19 rules:
nested lists and continuation paragraphs are indented 4 spaces, and a wrapped line must not
start with a number and a period, or it becomes a numbered list (a test checks this).
-->

# Executive summary

I built RepoPilot, a kit that makes Claude Code work like an engineer who already knows a
repository: its code, its history and its conventions. I evaluated it the way I would evaluate
any developer tool before rolling it out to a team: against a protocol fixed in advance, on real
bug fixes, with grading by the fixes' own hidden tests.

**The result is a trade-off.**

- **The kit resolved {{bugfix.test.resolved.kit}} of {{tasks.valid_test}} tasks.** Without it,
  Claude Code resolved {{bugfix.test.resolved.vanilla}}. So H1 (more tasks resolved) holds in
  this sample, by one task.
- **The kit took more turns, money and time in every task.** Per task, the median difference was
  {{bugfix.test.median_differences.turns|num}} more turns,
  {{bugfix.test.median_differences.total_tokens|k}} more tokens,
  {{bugfix.test.median_differences.cost_usd|usd4}} more money and
  {{bugfix.test.median_differences.wall_time_s|s1}} more time. So H2 (cheaper and better aimed)
  is rejected on cost.
- **The extra turns buy a structured workflow.** The kit's `fix-issue` skill makes the agent:
    - locate the definition through an AST-based symbol index;
    - fix the cause, not the symptom;
    - add a test, and run the related tests and then the whole suite.

    The kit's first edit landed in a file the real fix changes in
    {{bugfix.test.first_edit_in_fix_files.kit}} of {{tasks.valid_test}} runs, against
    {{bugfix.test.first_edit_in_fix_files.vanilla}} without it.
- **Where that structure mattered: t02.** Vanilla wrapped the exported names at the package's
  surface. The kit fixed the underlying strategy functions, as the upstream fix did. The hidden
  tests exercise those functions directly, so they caught the difference. This is one task, so
  it shows the mechanism, not a rate.
- **Retrieval stays on BM25.** On this laptop it's ready to search in
  {{retrieval.cost.bm25_ready_s|s1}} and answers a query in {{retrieval.cost.bm25_query_ms|ms1}}.
  Dense embeddings took {{retrieval.cost.dense_embed_s|int}} s
  ({{retrieval.cost.dense_embed_min|num}} minutes) and up to
  {{retrieval.cost.dense_peak_memory_gb|f2}} GB of memory. Hybrid search, which needs them, found
  one more of the {{retrieval.questions}} golden answers.
- **The full set of {{bugfix.test.runs}} test runs cost {{bugfix.test.totals.cost_usd.all|usd2}}**
  at list prices.

The method matters as much as the numbers. We enforced strict pre-registration gating:

- decisions fixed before any result;
- a frozen task set and a frozen grader;
- isolation and audit checks;
- a check that the two arms' sessions differ only by the kit;
- numbers that rebuild from the saved runs.

# 1. The problem and RepoPilot

On a repository it doesn't know, Claude Code behaves like a new engineer. It rediscovers the
structure, misses the conventions, and can't see why the code is the way it is. Teams that adopt
AI coding tools also rarely have evidence that their setup helps. I designed RepoPilot for the
first problem, and its evals for the second.

**The kit,** tagged `{{protocol.kit_tag}}`:

- **The repo-knowledge MCP server.** It's standard-library Python, over stdio, with four tools:

    - `search`: BM25 over code chunks with exact line ranges, tests, docs, configs, and the
      commits reachable from HEAD;
    - `find_symbol`: definitions and references, from an AST index;
    - `related_tests`;
    - `get_conventions`.

    Every answer cites `path:lines` or a commit.

- **The plugin:**

    - the skills `fix-issue`, `onboard` and `review`;
    - a read-only `reviewer` agent;
    - a SessionStart hook that tells Claude Code the kit is there;
    - a commit guard that blocks commits containing secrets or failing related tests.

- **The evals:**

    - a bug-fix eval, under a protocol fixed in advance;
    - a retrieval eval on a frozen golden question set;
    - smoke tests for isolation, the kit and `claude plugin eval`.

# 2. How I built it with Claude Code

I built RepoPilot on a Windows 10 laptop with no GPU and a Claude Pro plan. Claude
Code (Claude Opus 5.5) was the implementation engine. It worked inside a gated process I defined.

**The division of labour:**

- **I owned** the problem framing, the evaluation protocol and the acceptance gates. I made every
  decision that shaped the results.
- **Claude Code** implemented the code and tests, ran the analysis, and drafted the documents.
  Every step sat behind a plan I approved.

**The process:**

- **Plan mode for every component.** Every component started as a plan, and I approved each plan
  before any code was written. The plans are kept in `docs/plans/`.
- **Decisions recorded when made:** {{records.adrs}} architecture decision records.
- **A development log after every work block.** Each entry has my prompt verbatim, what was built,
  what went wrong and how it was caught, and what was decided.
- **Verified facts.** Every claim about Claude Code or netaddr that the code relied on was checked
  against its source first: the docs, the binary, the repository or a local run. Each is recorded
  in `docs/research/verified-facts.md`.
- **Standing rules,** in `CLAUDE.md`:

    - tests first for deterministic code;
    - no agent run without my explicit approval;
    - the frozen tasks change only with a new decision record;
    - the kit is changed only against dev tasks, and tagged before the test runs;
    - every commit is under my identity, with no user-profile paths in committed files.

# 3. Human-in-the-loop gating and architectural iterations

I designed the process so that no AI-produced plan, claim or number reached the results
unchecked. These gates did most of the work.

**1. A critical review before any code.** I didn't let the build start from the draft plan
as written:

> Don't just follow it. Review it critically: what's wrong, risky or missing?

That review, which Claude Code wrote under this gate, found that the draft's eval would have
leaked information to the agent under test:

- **The leak:** Claude Code loads `CLAUDE.md` from the working folder and its parents, so the
  project's own instructions would have reached the agent.
- **The blind spot:** the draft's planned arm check, a diff of the sessions' init events,
  couldn't see most of these leaks.

The isolation recipe (ADR-001, ADR-005) came out of this review. A smoke test showed the leaks
happening without the recipe and blocked with it.

**2. Hardening the grader before approval.** Before I approved the grader's design, I required
four changes:

- fail fast when the bug doesn't reproduce at the base;
- a hard timeout on every test run;
- a task becomes invalid if any FAIL_TO_PASS test is flaky;
- test runs block the network.

All four are part of the frozen grader (ADR-008). Validation then excluded one task, t01, whose
bug existed only on macOS.

**3. Keeping hints out of the issue texts.** I asked for issue texts that specify behaviour
without leaking the fix. A leak lint compares each issue with the fix's tokens.

- **Its first design** missed an identifier that appears equally often before and after the
  fix. It now counts every token on a line the fix changes.
- **The freeze:** I reviewed all {{tasks.issues_reviewed_by_tomer}} test issues before the task
  set was frozen as `tasks-v1`.

**4. Pinning the environment.** Checks showed that the pinned Claude Code didn't recognize the
model, so its cost estimate had no price behind it. I decided to:

- lock updates and keep Claude Code {{protocol.claude_code}};
- compute cost from the exact token counts.

Claude Code's own estimate later came out about {{bugfix.test.totals.estimate_over_cost|x0}}
higher than the computed cost.

**5. Decision rules fixed before results.**

- **The dev pilot's headroom rule:** if both arms resolved none or all of the dev tasks, I would
  decide on a stronger model. Both resolved all of them. A stronger model could only have tied
  at that ceiling, so I kept Haiku 5.5.
- **The retrieval rule:** a mode that needs embeddings has to beat BM25 by at least two
  questions.

**6. The over-claim check, applied to my own wording.** After the results, I proposed describing
the kit as trading turns for "architectural correctness and regression avoidance". Claude Code
flagged two parts as going beyond the data:

- no run broke an existing test, and on t02 it was vanilla's patch that kept the existing test
  passing;
- the correctness claim rested on one task.

So I kept the framing only where the data supports it. That is the framing in this report.

# 4. The evaluation

## 4.1 Design, fixed before any result

We enforced strict pre-registration gating. PROTOCOL v1 was committed with the frozen task set
before the kit existed and before any agent run, and it changes only through dated amendments.

- **Tasks.** We built {{tasks.built}} tasks from netaddr bug-fix commits made after its move to
  `pyproject.toml`. Of these, {{tasks.valid}} are valid: {{tasks.valid_test}} test and
  {{tasks.valid_dev}} dev. Each task has:

    - the fix's parent commit as its base;
    - an issue text that describes symptoms;
    - the fix's hidden tests, split into FAIL_TO_PASS and PASS_TO_PASS.

- **The arms.**

    - **Vanilla:** Claude Code under the isolation recipe.
    - **Kit:** the same, plus `--plugin-dir` and `--mcp-config`.

    The prompt, flags, environment, model and effort are the same in both arms, and the prompt
    never mentions the kit.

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

- **Amendment v2,** which I approved before the test runs:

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

**Case study, t02: a root-cause fix against a surface-level wrapper.** The issue says that
`netaddr.valid_ipv4('')` and `valid_ipv6('')` raise on an empty string instead of returning
`False`. In netaddr, those names are re-exports of the strategy modules' `valid_str` functions.

- **Vanilla** found the re-exports and the `raise` lines. It also found an existing test that
  asserts `ipv6.valid_str('')` raises.
    - It wrapped the two exported names in `netaddr/__init__.py`. That is a fix at the package's
      surface: the public aliases now return `False`, but `netaddr.strategy.ipv4.valid_str('')`
      and `ipv6.valid_str('')` still raise.
    - It passed the issue's reproduction and the full test suite.
- **The kit** followed its `fix-issue` workflow.
    - Its `search` and the AST-based `find_symbol` took it to the definitions in the strategy
      modules.
    - It fixed the functions there, as the upstream fix did.
    - It updated the existing test that encoded the old behaviour.
- **The hidden tests** call the strategy functions directly. They caught the difference: vanilla's
  patch fails them, and the kit's passes.

This is one task with one run per arm, and vanilla's patch is a defensible reading of the issue
as written. It shows the mechanism, not a rate. Had t02 gone the other way, the arms would have
tied.

## 5.2 H2: what the workflow costs

{{table:medians}}

{{figure:fig-turns|Figure 2. Turns per task, with the kit and without.}}

{{figure:fig-cost|Figure 3. Cost per task at list prices.}}

{{figure:fig-wall-time|Figure 4. Wall time per task.}}

The kit took more turns, money and time in every task, so H2 is rejected.

**What the extra turns buy is the workflow `fix-issue` enforces:**

- reproduce the bug;
- locate the cause through `search` and `find_symbol`;
- find the related tests;
- make the smallest fix at the cause;
- add a test, and run the related tests and then the whole suite;
- review the diff.

**The kit's first edit landed in a file the real fix changes** in
{{bugfix.test.first_edit_in_fix_files.kit}} runs, against
{{bugfix.test.first_edit_in_fix_files.vanilla}} for vanilla, a gap of one task (t02 again).

On these small, well-specified bugs, the structure mostly adds cost. Vanilla greps, reads, edits
and checks in fewer steps, and the grader discards an agent's own tests. In this sample, the
structure paid off once, in t02, where finding the right layer mattered.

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

## 5.6 Retrieval: quality against operational cost

{{figure:fig-retrieval|Figure 6. Retrieval on the golden set, by mode.}}

{{table:retrieval}}

**Quality.** On the {{retrieval.questions}} golden questions:

- BM25 found the answer in its top five {{retrieval.modes.bm25.hits@5}} times, and hybrid search
  {{retrieval.modes.hybrid.hits@5}} times.
- Dense search ranked answers higher, with an MRR@10 of {{retrieval.modes.dense.mrr@10|f3}}
  against BM25's {{retrieval.modes.bm25.mrr@10|f3}}.

**Operational cost,** on this laptop's CPU, for the same {{retrieval.cost.chunks|int}} chunks:

| | BM25 | Dense embeddings |
|---|---|---|
| Time to a searchable index | {{retrieval.cost.bm25_ready_s|s1}} | {{retrieval.cost.dense_embed_s|int}} s ({{retrieval.cost.dense_embed_min|num}} min) |
| Embedding model | None | Up to {{retrieval.cost.dense_peak_memory_gb|f2}} GB of memory while embedding |
| Query time, median | {{retrieval.cost.bm25_query_ms|ms1}} | not measured |

- **BM25's {{retrieval.cost.bm25_ready_s|s1}}** is a median over five builds. It's
  {{retrieval.cost.bm25_index_s|s1}} to chunk and index the repository plus
  {{retrieval.cost.bm25_engine_s|s1}} for BM25's statistics.
- **Its query times** come from {{retrieval.cost.bm25_queries|int}} queries, with a 95th
  percentile of {{retrieval.cost.bm25_query_p95_ms|ms1}}.
- **Embedding took {{retrieval.cost.dense_over_bm25_build|x0}} as long as BM25's whole build.** It
  would have to run for every task's base.

So BM25 stays the default (ADR-013). The rule fixed before any retriever ran required a mode
with embeddings to beat BM25 by at least two questions, and hybrid beat it by one.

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

# 6. Empirical failure modes in agentic tooling and evaluation

The failures that mattered came from assumptions that held in synthetic tests and broke against
production telemetry, real repositories or primary sources. I'd expect each pattern in any
agentic-tooling project.

- **Streaming telemetry that undercounts.**

    - In Claude Code's stream-json, `assistant` events carry each message's usage as it was when
      the message started.
    - The metrics parser's unit tests passed on synthetic streams that encoded the same
      assumption.
    - Only comparing per-request sums with the session's own totals, on a real transcript,
      exposed a large undercount of output tokens.
    - The fix takes each request's final usage (ADR-017). Since then the sums match Claude Code's
      totals in every run.

- **Synthetic tests against production event shapes.** The audit flagged a skill's injected text
  as an unexplained inbound message in the first real kit run. No synthetic test had included a
  skill, so the audit's model of a session was incomplete until real telemetry arrived.
- **Unverified claims from the coding agent.** Each of these was wrong, and each was caught by
  checking a primary source or a real run:

    - a docstring claimed fastembed adds the query instruction, and its source showed it doesn't;
    - a recorded "verified fact" said invoking a skill adds no message, but the session behind it
      never invoked a skill;
    - a plan described one task's bug wrongly;
    - a run summary was built from truncated logs.

    The critical review of the first draft plan also nearly "corrected" a CLI flag that does
    exist.

- **Tooling side effects.**

    - A full test run downloaded a model without approval: a network-marked test wasn't excluded
      by default. The suite now runs with `-m "not network"`.
    - Office automation left a hidden Word instance behind, and stamped the wrong user name into a
      document's metadata. The build now proves it owns its Word instance and sets the authors
      itself.

- **A gap in the process.** The arm-equivalence check, which the first plan marked "never cut",
  wasn't built until the end. It passed on every run, but it should have gated the results.
- **Narrative drift.** The story tends to outrun the data, mine included (section 3, gate 6).

**What made these catchable:**

- decisions fixed before results;
- frozen tasks and a frozen grader, checked by hash;
- every run's transcript saved and sanitized;
- metrics recomputed from the transcripts in tests;
- an approval before every agent run;
- a log that records mistakes as well as results.

# 7. Testing strategy

**What I tested** (pytest and ruff, with tests first for deterministic code):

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

- **Hygiene:** commits only under my identity, and no user-profile paths in committed files.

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
- **How it was caught:** the test was written first and run against the unscaled version. It put
  a weak candidate second.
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

    - The issue texts were written with knowledge of the fixes. The leak lint and my review limit
      the hints, but can't rule them out.
    - The kit was built in the same project that wrote the test issues. Three things limit that:
      the task set was frozen before the kit existed, the kit was changed against dev tasks only,
      and it was tagged before the test runs.

- **The pinned Claude Code doesn't recognize Haiku 5.5.** It assumes a smaller context window
  and output cap, in both arms alike. Two isolation gaps that later releases fixed are covered
  only by the audit.
- **One model and one platform.** The results may differ with a stronger model, on harder tasks,
  or elsewhere.
- **The retrieval benchmark ran on one laptop.** Its absolute times are this machine's.

# 9. Future work

- **Cut the kit's overhead on simple tasks** (`kit-v2`). For example, a lighter path in
  `fix-issue` when the issue already names the code. It needs new tasks to measure, because the
  test tasks have now been seen.
- **A Python launcher for the plugin that doesn't need `REPOPILOT_PYTHON`.** On Windows, `python3`
  is often only the Microsoft Store alias, and `plugin eval` withholds the variable.
- **The full Q&A eval on `claude plugin eval`,** with the judge checked against my own blind
  grades. The smoke test showed it can run.
- **More tasks, repeated runs, a stronger model on harder tasks, and a current Claude Code.**
- **Publishing the repository** and running CI.

# Appendix A. Rebuilding the results

```text
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m repopilot_eval final-report
.venv\Scripts\python.exe -m repopilot_eval eval-report --run-set test-haiku
.venv\Scripts\python.exe -m repopilot_eval rag-bench
.venv\Scripts\pytest.exe -m "not network"
```

- `final-report` rebuilds `docs/results/` (`results.json` and the charts) from the committed
  runs, and reruns the arm-equivalence check.
- `eval-report` rebuilds a run set's report.
- `rag-bench` times BM25 on the machine it runs on.
- The tests recompute every saved run's metrics from its transcript.
- New agent runs need the pinned Claude Code {{protocol.claude_code}} and an explicit approval.

# Appendix B. Repository map

| Path | What's there |
|---|---|
| `src/repopilot/` | The kit's MCP server, indexers and retrieval |
| `plugin/` | The plugin: skills, the reviewer agent, the hooks, `.mcp.json` |
| `src/repopilot_eval/` | The eval harness: task builder, grader, runner, audit, metrics, analysis |
| `eval/tasks/` | The frozen task set (`tasks-v1`) |
| `eval/PROTOCOL.md` | The pre-registered protocol and its amendment |
| `eval/runs/` | Every run: transcript, patch, grade, audit and metrics |
| `eval/rag/` | The golden set, the retrieval results and the BM25 benchmark |
| `docs/results/` | `results.json` and the charts in this report |
| `docs/DEVLOG.md`, `docs/decisions.md`, `docs/plans/` | The development log, the decision records, the plans |

# About this report

I wrote this report with Claude Code, which drafted it from the project's records: the
development log, the decision records, the approved plans and the committed results. I reviewed
and edited it. Every result in it is filled in from `docs/results/results.json`, which rebuilds
from the saved runs.

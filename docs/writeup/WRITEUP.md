---
title: "RepoPilot"
subtitle: "A proof-of-concept Claude Code kit, and an evaluation of whether it helps"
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

**The problem.** On a repository it doesn't know, Claude Code behaves like a new engineer. It
rediscovers the structure, misses the conventions, and can't see why the code is the way it is.
Teams that adopt AI coding tools also rarely have evidence that their setup helps.

**What I built.** RepoPilot is a kit that gives Claude Code a working map of a repository. An MCP
server searches the code, tests, docs and git history, and resolves symbols, related tests and
conventions. A plugin adds workflow skills, a read-only reviewer and a commit guard. The kit
ships with the evals that test whether any of it helps.

**How I evaluated it.** I compared Claude Code with and without the kit on
{{tasks.valid_test}} real bug fixes from netaddr, an open-source Python library. Each fix's own
hidden tests did the grading, and the protocol was fixed before the kit existed (section 4).

**What this is: a proof of concept.** The evaluation covers one repository and
{{tasks.valid_test}} bug fixes, with a single run per task in each arm.

- **What it shows:** the kit works end to end, what it costs, and one mechanism by which it can
  help. It also runs the full evaluation method, from frozen tasks to rebuildable results.
- **What it doesn't measure:** how much the kit helps.
    - I didn't test other benchmarks or repositories, nor many bugs.
    - A single run per task can't separate a real difference from run-to-run variation.

    Section 9 describes the follow-up that would turn it into a measurement.

**The result is a trade-off.** With the kit, Claude Code resolved {{bugfix.test.resolved.kit}}
of {{tasks.valid_test}} tasks; without it, {{bugfix.test.resolved.vanilla}}.

- **The kit cost more in every task.** It took more turns, money and time: per task, a median of
  {{bugfix.test.median_differences.turns|num}} more turns,
  {{bugfix.test.median_differences.total_tokens|k}} more tokens,
  {{bugfix.test.median_differences.cost_usd|usd4}} more money and
  {{bugfix.test.median_differences.wall_time_s|s1}} more time.
- **Those turns buy a structured workflow.** The `fix-issue` skill has the agent locate
  definitions through an AST-based symbol index, fix the cause rather than the symptom, and run
  the related tests and then the whole suite. The kit's first edit landed in a file the real fix
  changes in {{bugfix.test.first_edit_in_fix_files.kit}} of {{tasks.valid_test}} runs, against
  {{bugfix.test.first_edit_in_fix_files.vanilla}} without it.
- **One task separated the arms, and it shows the mechanism.** In
  {{bugfix.test.paired.kit_only|tasks}}, vanilla wrapped the exported names at the package's
  surface, while the kit fixed the underlying functions, as the upstream fix did. The hidden
  tests exercise those functions directly, so they caught the difference. With one run per arm,
  that is a mechanism, not a rate.

**Retrieval stays on BM25.** On this laptop, BM25 is ready to search in
{{retrieval.cost.bm25_ready_s|s1}} and answers a query in {{retrieval.cost.bm25_query_ms|ms1}}.
Dense embeddings took {{retrieval.cost.dense_embed_s|int}} s
({{retrieval.cost.dense_embed_min|num}} minutes) and up to
{{retrieval.cost.dense_peak_memory_gb|f2}} GB of memory. Hybrid search, which needs them, found
only one more of the {{retrieval.questions}} golden answers.

The full set of {{bugfix.test.runs}} test runs cost {{bugfix.test.totals.cost_usd.all|usd2}} at
list prices. Every number in this report rebuilds from the saved runs.

# 1. The problem and RepoPilot

On a repository it doesn't know, Claude Code behaves like a new engineer. It rediscovers the
structure, misses the conventions, and can't see why the code is the way it is. I designed
RepoPilot for that problem, and its evals for the second one: knowing whether the kit helps.

**The kit,** tagged `{{protocol.kit_tag}}`, has three parts:

- **The repo-knowledge MCP server** is standard-library Python over stdio. It has four tools:
    - `search`: BM25 over code chunks with exact line ranges, tests, docs, configs, and the
      commits reachable from HEAD;
    - `find_symbol`: definitions and references, from an AST index;
    - `related_tests`;
    - `get_conventions`.

    Every answer cites `path:lines` or a commit.
- **The plugin:**
    - the `fix-issue`, `onboard` and `review` skills;
    - a read-only `reviewer` agent;
    - a SessionStart hook that tells Claude Code the kit is there;
    - a commit guard that blocks commits containing secrets or failing related tests.
- **The evals:**
    - a bug-fix eval under a protocol fixed in advance;
    - a retrieval eval on a frozen set of golden questions;
    - smoke tests for isolation, for the kit, and for `claude plugin eval`.

# 2. How I built it with Claude Code

I built RepoPilot on a Windows 10 laptop with no GPU and a Claude Pro plan, with
Claude Code (Claude Opus 5.5) as the implementation engine.

- **My role:** frame the problem, design the evaluation protocol, set the acceptance gates, and
  make every decision that shaped the results.
- **Claude Code's role:** implement the code and tests, run the analysis, and draft the
  documents. Each step sat behind a plan I approved.

Five working practices kept that division honest:

- **Plan mode for every component.** Every component started as a plan, and I reviewed and
  approved each one before any code was written. A flaw caught in a plan costs one message; the
  same flaw caught in code costs a review-and-revert cycle. The plans are kept in `docs/plans/`.
- **Decisions on the record.** I recorded {{records.adrs}} architecture decisions as they were
  made, with their context and consequences. A later session can't quietly undo a choice whose
  reasoning it can read.
- **A log of mistakes, not only of progress.** After every work block, the development log
  captured my prompt verbatim, what was built, what went wrong and how it was caught.
- **Facts checked at the source.** Every claim about Claude Code or netaddr that the code relied
  on was checked against its primary source first: the docs, the binary, the repository or a
  local run. Each is recorded in `docs/research/verified-facts.md`.
- **Standing rules,** held in `CLAUDE.md` for every session:
    - tests first for deterministic code;
    - no agent run without my explicit approval;
    - the frozen tasks change only with a new decision record;
    - the kit is changed only against dev tasks, and tagged before the test runs;
    - every commit carries my identity, with no user-profile paths in committed files.

# 3. Human-in-the-loop gating and architectural iterations

I designed the process so that no plan, claim or number the AI produced could reach the results
unchecked. Six gates did most of that work.

**1. A critical review before any code.** The project started from a draft plan written in an
earlier session, and I didn't let the build start from it as written. My first instruction was:

> Don't just follow it. Review it critically: what's wrong, risky or missing?

Claude Code wrote that review, under this gate. It found that the draft's evaluation would have
leaked information to the agent under test:

- **The leak:** Claude Code loads `CLAUDE.md` from the working folder and every parent folder,
  so the project's own build instructions would have reached the agent being measured.
- **The blind spot:** the draft's planned arm check, a diff of the sessions' init events,
  couldn't see most leaks of this kind.

The isolation recipe (ADR-001, ADR-005) came out of this review. A smoke test then showed the
leaks happening without the recipe, and blocked with it.

**2. Hardening the grader before approval.** Before I approved the grader's design, I required
four changes:

- fail fast when a bug doesn't reproduce at the base commit;
- a hard timeout on every test run;
- a task becomes invalid if any of its FAIL_TO_PASS tests is flaky;
- the network is blocked during test runs.

All four are part of the frozen grader (ADR-008). Validation then excluded one task, t01: its
bug existed only on macOS, so its hidden tests already pass at the base on Windows.

**3. Keeping hints out of the issue texts.** Each task's issue text had to specify the expected
behaviour without leaking the fix. A leak lint compares every issue with the fix's tokens.

- **Its first design** missed an identifier that appears equally often before and after the
  fix. It now counts every token on a line the fix changes.
- **My review:** I read all {{tasks.issues_reviewed_by_tomer}} test issues myself before the task
  set was frozen as `tasks-v1`.

**4. Pinning the environment.** Checks before the runs showed that the pinned Claude Code didn't
recognize the `claude-haiku-5-5` model, so its built-in cost estimate had no price behind it. I
decided to:

- lock updates and keep Claude Code at {{protocol.claude_code}};
- compute cost from the exact per-request token counts instead.

Claude Code's own estimate later came out about {{bugfix.test.totals.estimate_over_cost|x0}}
higher than the computed cost.

**5. Decision rules fixed before results.** Two rules were written down before the data they
would judge.

- **The dev pilot's headroom rule:** if both arms resolved none or all of the dev tasks, I would
  decide on a stronger model. Both resolved all of them. A stronger model could only have tied
  at that ceiling, so I kept Haiku 5.5.
- **The retrieval rule:** a mode that needs embeddings has to beat BM25 by at least two golden
  questions to replace it.

**6. The over-claim check, applied to my own wording.** After the results, I proposed describing
the kit as trading turns for "architectural correctness and regression avoidance". Claude Code
flagged two parts as going beyond the data:

- no run broke an existing test, and on t02 it was vanilla's patch that kept the repository's
  existing test passing;
- the correctness claim rested on a single task.

I kept the framing only where the data supports it. That is the framing of this report.

# 4. The evaluation

## 4.1 Design, fixed before any result

We enforced strict pre-registration gating. PROTOCOL v1 was committed together with the frozen
task set before the kit existed and before any agent run, and it changes only through dated
amendments. Every choice that could bend a result was fixed there first: the tasks, the arms,
the limits, the grader and the analysis. The runner refuses to start a test run that doesn't
match it.

```text
netaddr bug-fix commit
  -> task: base commit, symptom-only issue, hidden tests
  -> isolated checkout at the base, one per arm and run
       vanilla: Claude Code under the isolation recipe
       kit:     the same + plugin + MCP server
                (its index is built before the clock starts)
  -> claude -p: Claude Code {{protocol.claude_code}}, {{bugfix.test.model}},
                {{protocol.wall_clock_min}} minutes, {{protocol.max_turns}} turns
  -> patch:      frozen grader, fresh checkout + hidden tests
                 -> resolved or not
  -> transcript: audit, metrics, arm-equivalence check
                 -> results.json
```

- **Tasks.** We built {{tasks.built}} tasks from netaddr bug-fix commits made after its move to
  `pyproject.toml`. Of these, {{tasks.valid}} are valid: {{tasks.valid_test}} test and
  {{tasks.valid_dev}} dev. Each task has:
    - the fix's parent commit as its base;
    - an issue text that describes symptoms only;
    - the fix's hidden tests, split into FAIL_TO_PASS and PASS_TO_PASS.
- **The arms.**
    - **Vanilla:** Claude Code under the isolation recipe.
    - **Kit:** the same, plus `--plugin-dir` and `--mcp-config`.

    The prompt, flags, environment, model and effort are identical, and the prompt never
    mentions the kit.
- **The runs:**
    - one run per arm per task;
    - a clock of {{protocol.wall_clock_min}} minutes and a cap of {{protocol.max_turns}} turns;
    - effort `{{protocol.effort}}`;
    - one rerun for an infrastructure error.

    The order of the arms is counterbalanced, with the fixed seed {{protocol.seed}}.
- **Grading.** The frozen grader works on a fresh checkout:
    - it applies the agent's patch and restores the original test files;
    - it adds the hidden tests and runs both groups.

    A task is resolved only if both groups pass.
- **Isolation (ADR-001, ADR-005).** Each session runs with `--restricted`, an allowlisted
  environment, `--strict-mcp-config`, no session persistence, and a network guard in the agent's
  Python. Each run is audited afterwards for its tool calls and network attempts.
- **Amendment v2,** which I approved before the test runs:
    - Claude Code {{protocol.claude_code}} pinned, with updates disabled;
    - the model `{{bugfix.test.model}}` and the kit `{{protocol.kit_tag}}`;
    - cost computed per request at list prices;
    - the metrics' definitions.

## 4.2 Checks on the runs

- **All {{bugfix.test.runs}} test runs ended normally,** with no infrastructure errors and no
  reruns. All {{bugfix.test.audits.clean}} audits are clean.
- **The per-request token sums equal Claude Code's own totals** in every run.
- **The two arms differ only by the kit.** For each task, the two sessions' init events differ
  only in the plugin, its skills and reviewer agent, and the MCP server and its tools.
    - That holds for {{equivalence.test.pairs}} test pairs and {{equivalence.pilot.pairs}} pilot
      pairs.
    - Every run shows Claude Code {{protocol.claude_code}} and the model `{{bugfix.test.model}}`.

# 5. Results

## 5.1 H1: resolved tasks

{{figure:fig-outcomes|Figure 1. Resolved per task and arm. The hidden tests decide.}}

The kit resolved {{bugfix.test.resolved.kit}} of {{tasks.valid_test}} tasks, and vanilla
resolved {{bugfix.test.resolved.vanilla}}. Both arms resolved
{{bugfix.test.paired.both|tasks}}. Only the kit resolved {{bugfix.test.paired.kit_only|tasks}}.

**Case study: t02, a root-cause fix against a surface-level wrapper.** The issue reports that
`netaddr.valid_ipv4('')` and `valid_ipv6('')` raise on an empty string instead of returning
`False`. In netaddr, those public names are re-exports of the strategy modules' `valid_str`
functions. So a fix can go in one of two places: at the package's surface, or in the functions
themselves.

Vanilla chose the surface.

- It found the re-exports and the `raise` lines, and an existing test asserting that
  `ipv6.valid_str('')` raises.
- It wrapped the two exported names in `netaddr/__init__.py`. The public aliases now return
  `False`, but `netaddr.strategy.ipv4.valid_str('')` and `ipv6.valid_str('')` still raise.
- That patch passed the issue's reproduction and the full existing suite. It's a defensible
  reading of the issue as written.

The kit followed its `fix-issue` workflow.

- Its `search` and the AST-based `find_symbol` led it to the definitions in the strategy modules.
- It fixed the functions there, as the upstream fix did.
- It updated the existing test that encoded the old behaviour.

The hidden tests exercise the strategy functions directly, so they caught the difference:
vanilla's patch fails them, and the kit's passes. With one run per arm, this shows a mechanism,
not a rate (section 8). Had t02 gone the other way, the arms would have tied.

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
- add a test, then run the related tests and the whole suite;
- review the diff.

The kit's first edit landed in a file the real fix changes in
{{bugfix.test.first_edit_in_fix_files.kit}} runs, against
{{bugfix.test.first_edit_in_fix_files.vanilla}} for vanilla. That one-task gap is t02 again.

On these small, well-specified bugs, the structure mostly added cost. Vanilla greps, reads, edits
and checks in fewer steps, and the grader discards an agent's own tests. In this sample, the
structure paid off once, in t02, where finding the right layer mattered.

## 5.3 How each arm searched: context-window dynamics

The two arms navigated netaddr differently.

| Tool | Vanilla runs | Kit runs |
|---|---|---|
| Grep (Claude Code's text search) | {{bugfix.test.tool_calls.vanilla.Grep}} | {{bugfix.test.tool_calls.kit.Grep}} |
| Read | {{bugfix.test.tool_calls.vanilla.Read}} | {{bugfix.test.tool_calls.kit.Read}} |
| Bash (mostly tests and reproductions) | {{bugfix.test.tool_calls.vanilla.Bash}} | {{bugfix.test.tool_calls.kit.Bash}} |
| `find_symbol` | none | {{bugfix.test.tool_calls.kit.mcp__repo-knowledge__find_symbol}} |
| `search` | none | {{bugfix.test.tool_calls.kit.mcp__repo-knowledge__search}} |
| `related_tests` | none | {{bugfix.test.tool_calls.kit.mcp__repo-knowledge__related_tests}} |

The counts are totals over each arm's nine runs.

**On netaddr, indexed lookups didn't save context.** It's a repository of about
{{retrieval.cost.chunks|int}} indexed chunks, and the kit runs used more tokens, not fewer: a
median of {{bugfix.test.medians.kit.total_tokens|k}} against
{{bugfix.test.medians.vanilla.total_tokens|k}}.

**The argument for them is about scale.**

- Text search returns matching lines without ranking them by relevance.
- In a large codebase, a broad pattern can spend much of the context window on near-misses.
- `search` returns a fixed number of results ranked by relevance, and `find_symbol` returns
  only a symbol's definitions and references. Every entry carries a citation.

This benchmark didn't test that on a large codebase. It's the first thing I would measure next
(section 9).

## 5.4 Kit usage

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

## 5.5 Per task

{{table:per-task}}

## 5.6 The dev pilot, reported separately

On the {{tasks.valid_dev}} dev tasks, both arms resolved all four: the kit resolved
{{bugfix.pilot.resolved.kit}} and vanilla {{bugfix.pilot.resolved.vanilla}}. As on the test
tasks, the kit took more turns (a median difference of
{{bugfix.pilot.median_differences.turns|num}}) and more money (a median difference of
{{bugfix.pilot.median_differences.cost_usd|usd4}}). The pilot chose the model and checked the
harness, and its results aren't pooled with the test results.

## 5.7 Retrieval: quality against operational cost

{{figure:fig-retrieval|Figure 6. Retrieval on the golden set, by mode.}}

{{table:retrieval}}

On the {{retrieval.questions}} golden questions:

- BM25 found the answer in its top five {{retrieval.modes.bm25.hits@5}} times, and hybrid search
  {{retrieval.modes.hybrid.hits@5}} times.
- Dense search ranked answers higher, with an MRR@10 of {{retrieval.modes.dense.mrr@10|f3}}
  against BM25's {{retrieval.modes.bm25.mrr@10|f3}}.

The two paths cost very different amounts on this laptop's CPU, for the same
{{retrieval.cost.chunks|int}} chunks:

| | BM25 | Dense embeddings |
|---|---|---|
| Time to a searchable index | {{retrieval.cost.bm25_ready_s|s1}} | {{retrieval.cost.dense_embed_s|int}} s ({{retrieval.cost.dense_embed_min|num}} min) |
| Embedding model | None | Up to {{retrieval.cost.dense_peak_memory_gb|f2}} GB of memory while embedding |
| Query time, median | {{retrieval.cost.bm25_query_ms|ms1}} | Not measured[^dense-latency] |

- **BM25's {{retrieval.cost.bm25_ready_s|s1}}** is the median of five builds:
  {{retrieval.cost.bm25_index_s|s1}} to chunk and index the repository, plus
  {{retrieval.cost.bm25_engine_s|s1}} for BM25's statistics.
- **Its query time** comes from {{retrieval.cost.bm25_queries|int}} queries, with a 95th
  percentile of {{retrieval.cost.bm25_query_p95_ms|ms1}}.
- **Embedding took {{retrieval.cost.dense_over_bm25_build|x0}} as long** as BM25's whole build,
  and it would have to run for every task's base.

So BM25 stays the default (ADR-013). The rule fixed before any retriever ran required a mode with
embeddings to beat BM25 by at least two questions, and hybrid beat it by one.

[^dense-latency]: Dense query latency wasn't measured, because no latency figure could have
changed the decision.

    - Dense retrieval was ruled out by the quality rule fixed before the run, which required a
      two-question gain over BM25. Hybrid search gained one.
    - Its {{retrieval.cost.dense_embed_s|int}} s embedding cost per index already made it
      impractical to rebuild for every task's base.

## 5.8 Smoke tests

- **Isolation.** Two runs, the second from a plain terminal.
    - Without the recipe, leaks appeared in the baseline session. For example, the project's
      `CLAUDE.md` and Claude Code's auto memory reached the agent.
    - With the recipe, every leak was closed.
- **The kit over both MCP routes.** Every check passed, both through the eval's `--mcp-config`
  and through the plugin's own `.mcp.json`, the route a real user gets.
- **`claude plugin eval` on native Windows.** One Q&A case (golden question g10) ran end to end
  with the real server, and both arms answered it.

    It ran on a copy of the plugin whose Python launcher was named directly, because
    `plugin eval` withholds the `REPOPILOT_PYTHON` variable the kit expects.

# 6. Empirical failure modes in agentic tooling and evaluation

My posture throughout was simple: verify, don't trust. The failures that mattered came from
assumptions that held in synthetic tests but broke against production telemetry, real
repositories or primary sources. I'd expect each pattern in any agentic-tooling project.

**1. Streaming telemetry that undercounts.** In Claude Code's stream-json output, `assistant`
events carry each message's token usage as it was when the message started.

- The metrics parser's unit tests passed, on synthetic streams that encoded the same assumption.
- Run on a real transcript, it counted only a small fraction of the output tokens that the
  session's own result event reported.

> **The fix.** Each request now takes its final usage from the stream's last `message_delta`
> event (ADR-017). A test compares every saved run's per-request sums with the session's own
> totals, and they match in all of them.

**2. Synthetic tests against production event shapes.** The audit flagged a skill's injected text
as an unexplained inbound message in the first real kit run. No synthetic test had included a
skill, so the audit's model of a session was incomplete until real telemetry arrived.

> **The fix.** The audit now recognizes injected skill text, tested first. The saved runs were
> audited again from their raw logs.

**3. Unverified claims from the coding agent.** Several confident statements turned out wrong:

- a docstring claimed that fastembed adds the query instruction, and fastembed's source showed
  it doesn't;
- a recorded "verified fact" said that invoking a skill adds no message, but the session behind
  it never invoked one;
- a plan described one task's bug wrongly;
- a run summary was built from truncated logs.

The critical review of the first draft plan even came close to "correcting" a CLI flag that does
exist.

> **The fix.** A standing rule: a claim is checked against its primary source or a real run
> before anything is built on it, and the check is recorded in the verified-facts log.

**4. Tooling side effects.**

- A full test run downloaded an embedding model without approval, because a network-marked test
  wasn't excluded by default.
- Office automation for this report left a hidden Word instance running, and stamped the wrong
  user name into the document's metadata.

> **The fix.** The suite runs with `-m "not network"`. The document build proves it owns its Word
> instance before using it, and sets the authors itself.

**5. A gap in the process.** The arm-equivalence check, which the first plan marked "never cut",
wasn't built until the end. It passed on every run, but it should have gated the results.

> **The fix.** It now runs whenever the results are rebuilt, and in the test suite.

**6. Narrative drift.** The story tends to outrun the data, mine included.

> **The fix.** The over-claim check in section 3 (gate 6) applies to my wording as much as to the
> agent's.

What made all six catchable was the same set of habits:

- decisions fixed before results;
- frozen tasks and a frozen grader, checked by hash;
- every run's transcript saved and sanitized;
- metrics recomputed from those transcripts in tests;
- an approval before every agent run;
- a log that records mistakes as well as results.

# 7. Testing strategy

Because this project evaluates another system, its own checks have to be tighter than the thing
it measures. I organized them as layers, from the cheapest to the most expensive.

| Layer | Type of check | What it catches |
|---|---|---|
| Unit tests | pytest, written first for deterministic code | Wrong chunk boundaries, ranking math, guard decisions, metric parsing |
| Integration tests | The MCP server over stdio; fixture git repositories | Tools that don't answer, citations that don't resolve, grader mistakes |
| End-to-end harness | A fake `claude` that replays a recorded stream and is graded for real | A runner, grader or report that breaks on a whole run |
| Isolation smoke tests | Real sessions with and without the recipe | Anything that leaks into the agent's session |
| Frozen grader | Hidden tests in a fresh checkout | Patches that don't fix the bug, or that break existing tests |
| Run audit | Every tool call and network attempt | A run that reached outside its checkout |
| Arm-equivalence check | Both arms' init events | Arms that differ by more than the kit |
| Recompute and staleness tests | Metrics, `results.json` and charts rebuilt from saved data | Numbers that drifted from the data |
| Hygiene tests | Committed files and commit identities | User-profile paths, the wrong author |

**What isn't tested, and why:**

- **Statistical significance.** With {{tasks.valid_test}} tasks and one run per arm, no test
  could show it (section 8).
- **Model contamination.** netaddr's fixes are probably in the model's training data. Both arms
  are affected alike.
- **Other platforms.** Every run was on Windows 10.
- **An OS sandbox.** Native Windows has none for Claude Code. Code the agent runs could read
  outside the checkout, and the audit sees only tool calls.
- **Every commit path through the guard,** such as aliases and scripts.
- **Large repositories.** See section 5.3.
- **The LLM judge for answer quality.** Only the smoke test of the Q&A eval ran.
- **CI.** The workflow exists, but the repository is local, so it has never run.

**A bug the tests caught: the MMR scale bug.** MMR weighs relevance against cosine similarity,
but the engine passed it raw RRF scores, which are far below 1. So the redundancy term would have
swamped relevance.

- **How it was caught:** the test was written first and run against the unscaled version. It
  ranked a weak candidate second.
- **The fix:** RRF scores are rescaled to the 0–1 range. That happened before any eval ran.

The commit guard had a similar case. In a `git add -A && git commit` command, the hook runs
before `git add`, so scanning only staged changes would miss new files. That case was written as
a test before the guard handled it.

**A bug the tests missed: the output-token undercount** (section 6). Every unit test passed,
because the synthetic streams encoded the same assumption as the parser. Only a real transcript,
compared with the session's own totals, showed the bug. That comparison is now part of the
checks.

# 8. Threats to validity and limitations

**Scope: a proof of concept.** Everything here comes from one repository (netaddr) and
{{tasks.valid_test}} test tasks, each run once per arm. No other benchmark or codebase was
tested, so nothing in this report generalizes beyond that setting.

**Stochasticity and a single run per arm (N = 1).** Agent runs are stochastic: the same model,
prompt and checkout can take a different path on a rerun, so any single task's outcome could
flip.

- With {{tasks.valid_test}} tasks and one run per arm, one flip moves an arm's count by one
  ninth.
- No significance test could separate the arms, because they disagree on a single task.
- The resolved counts describe this sample, not a rate.

**t02 shows a mechanism, not a proof.** It's a qualitative failure mode: a fix at the surface (a
wrapper over exported names) against a fix at the root, found through AST-based symbol lookup. It
isn't a deterministic or statistical result about how often the kit finds the root.

**Other limits:**

- **The ceiling.** Of the {{bugfix.test.runs}} runs, {{bugfix.test.resolved_runs}} resolved their
  task, which left H1 little room.
- **Narrow hidden tests.** In t02, and potentially in t07, a reasonable fix in another place
  fails.
- **Contamination,** as in section 7.
- **Who wrote what.**
    - The issue texts were written with knowledge of the fixes. The leak lint and my review limit
      the hints, but can't rule them out.
    - The kit was built in the same project that wrote the test issues. Three things limit that:
      the task set was frozen before the kit existed, the kit was changed against dev tasks only,
      and it was tagged before the test runs.
- **The pinned Claude Code doesn't recognize Haiku 5.5.**
    - It assumes a smaller context window and output cap, in both arms alike.
    - Two isolation gaps that later releases fixed are covered only by the audit.
- **One model, one platform, one laptop.** The results may differ with a stronger model, on
  harder tasks or larger repositories, or elsewhere. The benchmark's absolute times are this
  machine's.

# 9. Future work

**From a proof of concept to a measurement.** Three steps, each under a protocol fixed in advance
(an amendment for repeats on the same tasks, or a new protocol for new tasks):

- repeat each task 3–5 times per arm, to measure run-to-run variation and turn single outcomes
  into rates;
- run on many more bugs;
- add other repositories and benchmarks.

**After that:**

- **Cut the kit's overhead on simple tasks** (`kit-v2`), for example with a lighter path in
  `fix-issue` when the issue already names the code. It needs new tasks to measure, because the
  test tasks have now been seen.
- **Measure context usage on a large repository,** where indexed lookups should pay off against
  text search (section 5.3).
- **A Python launcher for the plugin that doesn't need `REPOPILOT_PYTHON`.** On Windows,
  `python3` is often only the Microsoft Store alias, and `plugin eval` withholds the variable.
- **The full Q&A eval on `claude plugin eval`,** with the judge checked against my own blind
  grades. The smoke test showed it can run.
- **More tasks, repeated runs, a stronger model on harder tasks, and a current Claude Code.**
- **Publish the repository** and run CI.

# Appendix A. Rebuilding the results

```text
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m repopilot_eval final-report
.venv\Scripts\python.exe -m repopilot_eval eval-report --run-set test-haiku
.venv\Scripts\python.exe -m repopilot_eval rag-bench
.venv\Scripts\pytest.exe -m "not network"
```

- **`final-report`** rebuilds `docs/results/` (`results.json` and the charts) from the committed
  runs, and reruns the arm-equivalence check.
- **`eval-report`** rebuilds a run set's report.
- **`rag-bench`** times BM25 on the machine it runs on.
- **The tests** recompute every saved run's metrics from its transcript.
- **New agent runs** need the pinned Claude Code {{protocol.claude_code}} and an explicit
  approval.

# Appendix B. Repository map

| Path | What's there |
|---|---|
| `src/repopilot/` | The kit's MCP server, indexers and retrieval |
| `plugin/` | The plugin: skills, the reviewer agent, the hooks, `.mcp.json` |
| `src/repopilot_eval/` | The eval harness: task builder, grader, runner, audit, metrics, analysis |
| `eval/tasks/` | The frozen task set (`tasks-v1`) |
| `eval/PROTOCOL.md` | The evaluation protocol and its amendment |
| `eval/runs/` | Every run: transcript, patch, grade, audit and metrics |
| `eval/rag/` | The golden set, the retrieval results and the BM25 benchmark |
| `docs/results/` | `results.json` and the charts in this report |
| `docs/DEVLOG.md`, `docs/decisions.md`, `docs/plans/` | The development log, the decision records, the plans |

*This report was authored by Tomer Shulman, utilizing Claude Code as an execution engine to
synthesize raw telemetry, execution traces, and pre-registered artifacts under strict human
supervision.*

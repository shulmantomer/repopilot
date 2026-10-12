---
title: "RepoPilot"
subtitle: "A proof-of-concept Claude Code kit, and an evaluation of whether it helps"
author: "Tomer Shulman"
---

<!--
Source of the Word document (python -m repopilot_eval writeup). Every result is a double-brace
placeholder (key, then an optional format) into docs/results/results.json. pandoc 1.19 rules:
nested lists and continuation paragraphs are indented 4 spaces, and a wrapped line must not
start with a number and a period, or it becomes a numbered list (a test checks this).
-->

# Executive summary

**Demo:** a live session, step by step with what each step shows, closes this report ("Demo of
the work").

**The problem.** On a repository it doesn't know, Claude Code behaves like a new engineer. It
rediscovers the structure, misses the conventions, and can't see why the code is the way it is.

**The goal.** Make Claude Code work on an unfamiliar repository as if it already knew it, and
measure honestly whether that helps: on real bugs, against Claude Code without the kit.

**What I built.** RepoPilot is a kit that gives Claude Code a working map of a repository. An MCP
server searches the code, tests, docs and git history, and resolves symbols, related tests and
conventions. A plugin adds workflow skills, a read-only reviewer and a commit guard. The kit
ships with the evals that test whether any of it helps.

**How I evaluated it.** I compared Claude Code with and without the kit on
{{tasks.valid_test}} real bug fixes from netaddr, an open-source Python library. Each fix's own
tests, hidden from the agent, did the grading, and the protocol was fixed before the kit existed
(section 4). It asked two questions: does the kit help Claude Code fix more of the bugs (H1), and
does it get there more cheaply and directly (H2)?

**What this is: a proof of concept.** The evaluation covers one repository and
{{tasks.valid_test}} bug fixes, with {{bugfix.rounds.runs_per_arm}} runs per task in each arm:
with the kit, and without it ("vanilla").

- **What it shows:**
    - the kit works end to end.
    - what it costs.
    - how much single runs vary.
    - the full evaluation method, from frozen tasks to rebuildable results.
- **What it doesn't measure:** how much the kit helps on bugs in general.
    - I didn't test other benchmarks or repositories, nor many bugs.
    - With {{tasks.valid_test}} tasks, a test can only detect a difference that shows up in most
      of them.

    Section 9 describes the follow-up that would turn it into a measurement.

**The result is a trade-off, and only its cost side is measurable here.** Each task ran
{{bugfix.rounds.runs_per_arm}} times per arm.

- **The kit cost more, in every task.**
    - **Per task, a median of:** {{bugfix.rounds.h2.turns.median_difference|num}} more turns,
      {{bugfix.rounds.h2.total_tokens.median_difference|k}} more tokens and
      {{bugfix.rounds.h2.cost_usd.median_difference|usd4}} more money, at list prices.
    - **Statistically detectable:** all {{tasks.valid_test}} tasks point the same way, so p =
      {{bugfix.rounds.h2.turns.p|p}} for each, and {{bugfix.rounds.h2.turns.p_holm|p}} after
      adjusting for five tests.
    - **Wall time:** a median of {{bugfix.rounds.h2.wall_time_s.median_difference|s1}} longer, in
      {{bugfix.rounds.h2.wall_time_s.kit_higher}} of the {{tasks.valid_test}} tasks.
- **Resolved runs didn't separate the arms.**
    - **The counts:** with the kit, Claude Code resolved {{bugfix.rounds.h1.totals.kit}} of
      {{bugfix.rounds.h1.out_of}} runs; without it, {{bugfix.rounds.h1.totals.vanilla}}. The test
      gives p = {{bugfix.rounds.h1.p|p}}.
    - **Two of vanilla's three misses came from the audit, not the hidden tests.** The audit
      checks every tool call, and counts any read outside the task's checkout as an escape.
      Claude Code itself moved a slow check script to the background, and had the agent read its
      output file, which sits outside the checkout.
- **The extra turns buy a structured workflow.** The `fix-issue` skill has the agent:
    - locate definitions through an AST-based symbol index.
    - fix the cause.
    - run the related tests, then the whole suite.

    On these small bugs, no outcome that was measured improved with it.
- **One run per task would have misled.**
    - **The same count, different causes:** each round alone gave the same count,
      {{bugfix.rounds.variation.resolved_per_round.1.kit}} against
      {{bugfix.rounds.variation.resolved_per_round.1.vanilla}}, from different tasks and for
      different reasons.
    - **t02 didn't recur:** in round 1, vanilla wrapped the exported names while the kit fixed
      the root, and only the kit passed. In rounds 2 and 3, vanilla fixed the root too.

**Terms used in this report:**

| Term | Meaning |
|----------|------------------------------------------|
| Kit, vanilla | The two arms of the comparison: Claude Code with RepoPilot installed, and the same Claude Code without it. |
| Task | One real netaddr bug: the code as it was before the fix, and an issue text that describes the symptom, not the cause. t02 to t10 are the nine test tasks. |
| Hidden tests | The tests that came with the real fix, kept from the agent. FAIL_TO_PASS (F2P) tests fail before the fix and must pass after it; PASS_TO_PASS tests must keep passing. |
| Grader | The program that applies the agent's patch to a fresh checkout and runs the hidden tests. |
| Audit | A check of every tool call in a run. A run that read or wrote outside its checkout is unresolved, whatever the hidden tests say. |
| Resolved | The hidden tests pass and the audit is clean. |
| Round | One run of every task in both arms, back to back. There were three. |
| H1, H2 | The two hypotheses, fixed before the kit existed. H1: with the kit, Claude Code resolves more tasks. H2: with the kit, runs are cheaper and better aimed. |
| Sign-flip test | The significance test: how likely the per-task differences would point this consistently one way if the kit made no difference. |
| BM25, recall@5, MRR@10 | A classic keyword-ranking search; how often the right answer is in the top five results; the average of 1 over the rank of the first right answer in the top ten (1 is best). |

# 1. The problem and RepoPilot

On a repository it doesn't know, Claude Code rediscovers the structure, misses the conventions,
and can't see why the code is the way it is. I designed RepoPilot for that problem, and its evals
to answer a second one: whether the kit actually helps.

**The kit,** tagged `{{protocol.kit_tag}}`, has three parts:

- **The repo-knowledge MCP server** is standard-library Python over stdio. It has four tools:
    - `search`: BM25 over code chunks with exact line ranges, tests, docs, configs, and the
      commits reachable from HEAD.
    - `find_symbol`: definitions and references, from an AST index.
    - `related_tests`.
    - `get_conventions`.

    Every answer cites `path:lines` or a commit.
- **The plugin:**
    - the `fix-issue`, `onboard` and `review` skills.
    - a read-only `reviewer` agent.
    - a SessionStart hook that tells Claude Code the kit is there.
    - a commit guard that blocks commits containing secrets or failing related tests.
- **The evals:**
    - a bug-fix eval under a protocol fixed in advance.
    - a retrieval eval on a frozen set of golden questions.
    - smoke tests for isolation, for the kit, and for `claude plugin eval`.

# 2. How I built it with Claude Code

I built RepoPilot on a Windows 10 laptop with no GPU and a Claude Pro plan, with
Claude Code (Claude Opus 5.5) as the implementation engine.

- **My role:** frame the problem, architect the solution, design the evaluation and testing
  protocol, set the acceptance gates, and make every decision that shaped the results.
- **Claude Code's role:** implement the codebase, flesh out test suites under my
  specifications, run the analysis, and draft the documents. Every step sat behind an explicit
  plan I reviewed and approved.

Five working practices kept that division honest:

- **Plan mode for every component.** Every component started as a plan, and I reviewed and
  approved each one before any code was written. A flaw caught in a plan costs one message. The
  same flaw caught in code costs a review-and-revert cycle.
- **Decisions on the record.** I recorded {{records.adrs}} architecture decisions as they were
  made, with their context and consequences. A later session can't quietly undo a choice whose
  reasoning it can read.
- **A log of mistakes, not only of progress.** After every work block, the development log
  captured my prompt verbatim, what was built, what went wrong and how it was caught.
- **Facts checked at the source.** Every claim about Claude Code or netaddr that the code relied
  on was checked against its primary source first: the docs, the binary, the repository or a
  local run.
- **Standing rules,** held in `CLAUDE.md` for every session:
    - tests first for deterministic code.
    - no agent run without my explicit approval.
    - the frozen tasks change only with a new decision record.
    - the kit is changed only against dev tasks, and tagged before the test runs.

# 3. Human-in-the-loop gating and architectural iterations

I designed the process so that no plan, claim or number the AI produced could reach the results
unchecked. Seven gates did most of that work.

**1. A critical review before any code.** The project originated from a draft plan from an
earlier session, but I refused to begin implementation directly from it. I prompted Claude Code
with explicit adversarial instructions to critique the plan: what is architecturally flawed,
risky, or missing?

Through this guided stress-test, we uncovered a vulnerability in the draft evaluation:

- **The leak:** Claude Code automatically loads `CLAUDE.md` from the current and all parent
  directories, meaning the harness's own internal instructions would have leaked into the
  benchmarked agent.
- **The blind spot:** the draft's planned arm check diffed the sessions' init events (the record
  Claude Code writes at startup, with its tools, plugins and servers). It was blind to leaks of
  the project's own instructions like this one.

The isolation recipe came out of that review: a fixed set of Claude Code flags and environment
settings that keeps the agent's session to its task. I approved it once a smoke test proved it:
the leaks reproduced without the recipe, and were completely sealed with it.

**2. Hardening the grader before approval.** Before I approved the grader's design, I required
four changes:

- fail fast when a bug doesn't reproduce at the base commit;
- a hard timeout on every test run;
- a task becomes invalid if any of its FAIL_TO_PASS tests is flaky;
- the network is blocked during test runs.

All four are part of the frozen grader. Validation then excluded one task, t01: its bug existed
only on macOS, so its hidden tests already pass at the base on Windows.

**3. Keeping hints out of the issue texts.** Each task's issue text had to specify the expected
behaviour without leaking the fix. A leak lint compares every issue with the fix's tokens.

- **Its first design** missed an identifier that appears equally often before and after the
  fix. It now counts every token on a line the fix changes.
- **My review:** I read all {{tasks.issues_reviewed_by_tomer}} test issues myself before the task
  set was frozen.

**4. Pinning the environment.** Checks before the runs showed that the pinned Claude Code didn't
recognize the `claude-haiku-5-5` model, so its built-in cost estimate had no price behind it. I
decided to:

- lock updates and keep Claude Code at {{protocol.claude_code}};
- compute cost from the exact per-request token counts instead.

Claude Code's own estimate later came out about {{bugfix.rounds.totals.estimate_over_cost|x0}}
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

**7. More runs before trusting the comparison.** The first round ran each task once per arm. I
judged that too little to measure, because one run can't separate a real difference from the
variation between runs. So I asked for more, and chose two more rounds: three runs per arm per
task in all.

- **The constraint:** Claude Code pointed out that the protocol allowed amendments only before any
  test result was seen.
- **The answer:** the new rounds got their own follow-up protocol. It fixed the rounds,
  the order of the arms and the analysis, and it was committed before any new run. The runner
  refuses any round it doesn't register.

The rounds also tested the t02 contrast that gate 6 had found thin. It didn't recur, as
section 5.1 shows.

# 4. The evaluation

**What a task looks like.** In t02, the issue text says that `netaddr.valid_ipv4('')` raises an
error on an empty string instead of returning `False`. The agent gets that text and the
repository as it was just before the real fix. It never sees the tests that came with the fix:
they run afterwards, and decide whether its patch works.

## 4.1 Design, fixed before any result

We enforced strict pre-registration gating. The protocol, the written plan for the evaluation,
was committed together with the frozen task set before the kit existed and before any agent run,
and it changes only through dated amendments. Every choice that could bend a result was fixed
there first: the tasks, the arms, the limits, the grader and the analysis. The repeated rounds
came later, under a follow-up protocol written after the first round's results and committed
before any new run. The runner refuses to start a test run that doesn't match them.

- **The two hypotheses,** fixed before the kit existed:
    - **H1:** with the kit, Claude Code resolves more tasks.
    - **H2:** with the kit, runs are cheaper and better aimed. That means fewer turns, tokens and
      dollars, fewer files read before the first edit, and a first edit more often in a file the
      real fix changes.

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
    - {{bugfix.rounds.runs_per_arm}} runs per arm per task, in rounds;
    - a clock of {{protocol.wall_clock_min}} minutes and a cap of {{protocol.max_turns}} turns;
    - effort `{{protocol.effort}}`;
    - one rerun for an infrastructure error.

    In each round, the two arms of a task run back to back. Round 1's arm order is
    counterbalanced with the fixed seed {{protocol.seed}}. Round 2 reverses it in every task,
    and round 3 repeats it.
- **Grading.** The frozen grader works on a fresh checkout:
    - it applies the agent's patch and restores the original test files;
    - it adds the hidden tests and runs both groups.

    A task is resolved only if both groups pass.
- **Isolation.** Each session runs with `--restricted`, an allowlisted environment,
  `--strict-mcp-config`, no session persistence, and a network guard in the agent's Python. Each
  run is audited afterwards for its tool calls and network attempts.
- **The protocol's amendment,** which I approved before the test runs:
    - Claude Code {{protocol.claude_code}} pinned, with updates disabled;
    - the model `{{bugfix.test.model}}`, and the kit's tagged version, `{{protocol.kit_tag}}`;
    - cost computed per request at list prices;
    - the metrics' definitions.
- **The follow-up protocol.** It was written after round 1, so it states what had been
  seen. It fixes rounds 2 and 3, their order and the analysis below. Nothing else changes: the
  same tasks, kit, model, Claude Code, command line and grader.
- **The analysis.** Tasks are the units.
    - Each task's runs are summed up per arm: a resolved count, and the median of each metric.
    - The arms are then compared task by task.
    - **The test:** an exact sign-flip test asks how often the {{tasks.valid_test}} per-task
      differences would sum as far from zero if the arm labels didn't matter. Holm's method
      adjusts the five H2 metrics.
    - **What it can show:** with {{tasks.valid_test}} tasks, the smallest possible p is 2 in 512
      (about 0.004), reached only when every task points the same way. One task alone can never
      reach significance.

## 4.2 Checks on the runs

- **All {{bugfix.rounds.runs}} test runs ended normally,** over
  {{bugfix.rounds.runs_per_arm}} rounds, with no infrastructure errors and no reruns.
- **{{bugfix.rounds.audits.clean}} of the {{bugfix.rounds.audits.runs}} audits are clean.** The
  two that aren't, vanilla's t05 runs in rounds 2 and 3, are covered in section 5.1.
- **The per-request token sums equal Claude Code's own totals** in every run.
- **The two arms differ only by the kit.** For each task in each round, the two sessions' init
  events differ only in the plugin, its skills and reviewer agent, and the MCP server and its
  tools.
    - That holds for {{equivalence.rounds.pairs}} test pairs (a pair per task in each round) and
      {{equivalence.pilot.pairs}} pilot pairs.
    - Every run shows Claude Code {{protocol.claude_code}} and the model `{{bugfix.test.model}}`.

# 5. Results

## 5.1 H1: resolved tasks

{{figure:fig-outcomes|Figure 1. Resolved per run, task and arm, over three rounds. The hidden tests decide, and the audit can overrule them.}}

With the kit, Claude Code resolved {{bugfix.rounds.h1.totals.kit}} of
{{bugfix.rounds.h1.out_of}} runs. Without it, {{bugfix.rounds.h1.totals.vanilla}}. So H1 holds
in this sample, but the test can't separate the arms (p = {{bugfix.rounds.h1.p|p}}). The
difference sits in two tasks, and two tasks can't reach significance.

| Round | Kit | Vanilla | Vanilla's unresolved run |
|---|---|---|---|
| 1 | {{bugfix.rounds.variation.resolved_per_round.1.kit}} | {{bugfix.rounds.variation.resolved_per_round.1.vanilla}} | t02: the hidden tests failed |
| 2 | {{bugfix.rounds.variation.resolved_per_round.2.kit}} | {{bugfix.rounds.variation.resolved_per_round.2.vanilla}} | t05: the audit |
| 3 | {{bugfix.rounds.variation.resolved_per_round.3.kit}} | {{bugfix.rounds.variation.resolved_per_round.3.vanilla}} | t05: the audit |

**Two of the three came from the audit, not the grader.** Both were vanilla's t05 runs (t05 is a
bug in slicing a network's list of addresses), in rounds 2 and 3, and both went the same way:

- **The check:** the agent wrote one that compared every combination of start, stop and step
  with Python's own list slicing, on networks of up to 256 addresses. It ran past Bash's
  120-second timeout.
- **Claude Code's response:** it moved the command to the background and told the agent to
  read its output file. That file sits in Claude Code's temporary folder, outside the checkout.
- **The audit:** the agent read it, and the audit counted the read as a violation. The frozen
  rule makes such a run unresolved, although the grader had resolved both patches.

The rule stays as pre-registered, because it can't tell this case from a real escape without a
judgment made after the fact.

- **A post-hoc view:** by the grader alone, the counts are
  {{bugfix.rounds.post_hoc.grader_only.totals.kit}} and
  {{bugfix.rounds.post_hoc.grader_only.totals.vanilla}} (p =
  {{bugfix.rounds.post_hoc.grader_only.p|p}}).
- **No other run, in either arm,** had a command moved to the background.

**Case study: t02, a contrast that didn't recur.** The issue reports that `netaddr.valid_ipv4('')`
and `valid_ipv6('')` raise on an empty string instead of returning `False`. In netaddr, those
public names are re-exports of the strategy modules' `valid_str` functions.

- **Two places for a fix:** at the package's surface, or in the functions themselves.
- **The hidden tests call the functions directly.**

What each arm did:

- **In round 1, vanilla chose the surface.**
    - It wrapped the two exported names in `netaddr/__init__.py`.
    - That passed the issue's reproduction and the full existing suite, a defensible reading of
      the issue as written.
    - But the functions still raised, so the hidden tests failed.
- **The kit fixed the functions in all three rounds,** as the upstream fix did.
    - Its `search` and the AST-based `find_symbol` led it to the definitions in the strategy
      modules.
    - It updated the existing test that encoded the old behaviour.
- **In rounds 2 and 3, vanilla fixed the functions too,** and both arms resolved t02.

So round 1's contrast was one run's path, not a difference between the arms. The kit reached
the root in three runs of three and vanilla in two; three runs can't tell those apart.

## 5.2 H2: what the workflow costs

{{table:medians}}

How to read the table:

- **The arms' medians** are over each arm's {{bugfix.rounds.h1.out_of}} runs.
- **The differences** are per task, between the arms' medians of that task's
  {{bugfix.rounds.runs_per_arm}} runs.
- **The p-values** are the sign-flip test's, adjusted by Holm's method across the five H2
  metrics.

{{figure:fig-turns|Figure 2. Turns per task: each run, and each arm's median.}}

{{figure:fig-cost|Figure 3. Cost per task at list prices: each run, and each arm's median.}}

**H2 is rejected, and the opposite is statistically detectable.**

- **In all {{tasks.valid_test}} tasks,** the kit took more turns, tokens and money: p =
  {{bugfix.rounds.h2.turns.p_holm|p}} after adjustment.
- **Where both arms resolved the task,** the cost gap was a median of
  {{bugfix.rounds.both_resolved.cost_usd.median_difference|usd4}} per task.
- **Wall time,** which the protocol describes without a test, was longer in
  {{bugfix.rounds.h2.wall_time_s.kit_higher}} of the {{tasks.valid_test}} tasks.

**Aim didn't differ.**

- **First edits:** the first edit landed in a file the real fix changes in
  {{bugfix.rounds.h2.first_edit_in_fix_files.totals.kit}} kit runs and
  {{bugfix.rounds.h2.first_edit_in_fix_files.totals.vanilla}} vanilla runs.
- **Files read before the first edit:** the median per-task difference was
  {{bugfix.rounds.h2.files_read_before_first_edit.median_difference|num}} files.

**What the extra turns buy is the workflow `fix-issue` enforces:**

- reproduce the bug;
- locate the cause through `search` and `find_symbol`;
- find the related tests;
- make the smallest fix at the cause;
- add a test, then run the related tests and the whole suite;
- review the diff.

On these small, well-specified bugs, the structure added cost without a measured gain. Vanilla
greps, reads, edits and checks in fewer steps, and the grader discards an agent's own tests.

## 5.3 Run-to-run variation

The three rounds show how far a single run can mislead.

- **The outcomes moved, but the count didn't.**
    - Each round alone gave the same count: with the kit,
      {{bugfix.rounds.variation.resolved_per_round.1.kit}} resolved runs; without it,
      {{bugfix.rounds.variation.resolved_per_round.1.vanilla}} of {{tasks.valid_test}}.
    - But the task vanilla lost changed, from t02 in round 1 to t05 in rounds 2 and 3, and for
      different reasons.
    - Only {{bugfix.rounds.variation.outcomes_varied|count}} task-and-arm cells changed outcome
      between rounds, both of them vanilla's.
- **Costs moved within a task, but rarely across the gap between the arms.**
    - A task's three runs typically spanned about
      {{bugfix.rounds.variation.relative_range.turns.kit|pct}} of their median in turns with the
      kit, and {{bugfix.rounds.variation.relative_range.turns.vanilla|pct}} without it.
    - For cost, the spans were {{bugfix.rounds.variation.relative_range.cost_usd.kit|pct}} and
      {{bugfix.rounds.variation.relative_range.cost_usd.vanilla|pct}}.
    - Even so, in the {{bugfix.rounds.variation.single_runs.turns.pairs}} task-round pairs, the
      kit's run used more turns than vanilla's in
      {{bugfix.rounds.variation.single_runs.turns.kit_higher}}, more money in
      {{bugfix.rounds.variation.single_runs.cost_usd.kit_higher}}, and more tokens in
      {{bugfix.rounds.variation.single_runs.total_tokens.kit_higher}} of them.
- **The new rounds alone tell the same story.** Rounds 2 and 3 were run after the follow-up was
  written, unlike round 1.
    - **Resolved:** the kit {{bugfix.rounds.new_rounds_only.h1.totals.kit}} of
      {{bugfix.rounds.new_rounds_only.h1.out_of}}, vanilla
      {{bugfix.rounds.new_rounds_only.h1.totals.vanilla}} (p =
      {{bugfix.rounds.new_rounds_only.h1.p|p}}).
    - **Cost:** the kit higher in turns, tokens and money in all {{tasks.valid_test}} tasks (p =
      {{bugfix.rounds.new_rounds_only.h2.turns.p_holm|p}} after adjustment).

    So round 1 doesn't drive the result.

**The lesson for the method:** the same headline count can come from different cases each time.
Three runs per task were enough to show that. Estimating rates needs more (section 9).

## 5.4 How each arm searched: context-window dynamics

The two arms navigated netaddr differently.

| Tool | Vanilla runs | Kit runs |
|---|---|---|
| Grep (Claude Code's text search) | {{bugfix.rounds.tool_calls.vanilla.Grep}} | {{bugfix.rounds.tool_calls.kit.Grep}} |
| Read | {{bugfix.rounds.tool_calls.vanilla.Read}} | {{bugfix.rounds.tool_calls.kit.Read}} |
| Bash (mostly tests and reproductions) | {{bugfix.rounds.tool_calls.vanilla.Bash}} | {{bugfix.rounds.tool_calls.kit.Bash}} |
| `find_symbol` | none | {{bugfix.rounds.tool_calls.kit.mcp__repo-knowledge__find_symbol}} |
| `search` | none | {{bugfix.rounds.tool_calls.kit.mcp__repo-knowledge__search}} |
| `related_tests` | none | {{bugfix.rounds.tool_calls.kit.mcp__repo-knowledge__related_tests}} |

The counts are totals over each arm's {{bugfix.rounds.h1.out_of}} runs.

**On netaddr, indexed lookups didn't save context.** It's a repository of about
{{retrieval.cost.chunks|int}} indexed chunks, and the kit runs used more tokens, not fewer: a
median of {{bugfix.rounds.medians.kit.total_tokens|k}} against
{{bugfix.rounds.medians.vanilla.total_tokens|k}}.

**The argument for them is about scale.**

- Text search returns matching lines without ranking them by relevance.
- In a large codebase, a broad pattern can spend much of the context window on near-misses.
- `search` returns a fixed number of results ranked by relevance, and `find_symbol` returns
  only a symbol's definitions and references. Every entry carries a citation.

This benchmark didn't test that on a large codebase. It's the first thing I would measure next
(section 9).

## 5.5 Kit usage

Every kit run used the kit, and the session context reached all of them
({{bugfix.rounds.kit_usage.session_context_runs}}). Usage across the
{{bugfix.rounds.kit_usage.runs}} kit runs:

| Part of the kit | Runs that used it |
|---|---|
| `find_symbol` | {{bugfix.rounds.kit_usage.tool_runs.find_symbol}} |
| `fix-issue` skill | {{bugfix.rounds.kit_usage.skill_runs.repopilot:fix-issue}} |
| `search` | {{bugfix.rounds.kit_usage.tool_runs.search}} |
| `related_tests` | {{bugfix.rounds.kit_usage.tool_runs.related_tests}} |
| `get_conventions` | {{bugfix.rounds.kit_usage.tool_runs.get_conventions}} |
| Reviewer agent | {{bugfix.rounds.kit_usage.reviewer_runs}} |

## 5.6 Retrieval: quality against operational cost

The retrieval eval asks {{retrieval.questions}} golden questions about netaddr, each with a known
answer location, and compares four ways to search:

- **bm25:** keyword ranking alone;
- **dense:** similarity of embedding vectors;
- **hybrid:** the two rankings merged;
- **hybrid-mmr:** hybrid, then reordered so the results don't repeat each other.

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

So BM25 stays the default. The rule fixed before any retriever ran required a mode with
embeddings to beat BM25 by at least two questions, and hybrid beat it by one.

[^dense-latency]: Dense query latency wasn't measured, because no latency figure could have
changed the decision.

    - Dense retrieval was ruled out by the quality rule fixed before the run, which required a
      two-question gain over BM25. Hybrid search gained one.
    - Its {{retrieval.cost.dense_embed_s|int}} s embedding cost per index already made it
      impractical to rebuild for every task's base.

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
> event. A test compares every saved run's per-request sums with the session's own totals, and
> they match in all of them.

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

**6. Narrative drift.** The story tends to outrun the data, mine included. Round 1's t02 case
was the clearest example: one run's contrast looked like a mechanism, and it didn't recur.

> **The fix.** The over-claim check in section 3 (gate 6) applies to my wording as much as to the
> agent's, and a result now needs repeated runs before it carries a claim.

**7. An agent tool's own behaviour against the evaluation's rules.** In two runs, a check script
outran Bash's 120-second timeout.

- **What Claude Code did:** it moved the script to the background, and told the agent to read
  its output file, outside the checkout.
- **What the audit did:** it counted the read as an escape, and the frozen rule made both runs
  unresolved, although the grader had resolved them (section 5.1).
- **Why it matters:** the rule did what it was written to do, but it was written without this
  case in mind.

> **The fix, for the next protocol:** before any run, decide how a session's own task-output
> files are treated, and say so in the audit's rules. This study keeps its rule, and reports the
> grader-only count as post hoc.

What made all seven catchable was the same set of habits:

- decisions fixed before results;
- frozen tasks and a frozen grader, checked by hash;
- every run's transcript saved and sanitized;
- metrics recomputed from those transcripts in tests;
- an approval before every agent run;
- a log that records mistakes as well as results.

# 7. Testing strategy

Because this project evaluates another system, its own checks have to be tighter than the thing
it measures. I organized them as layers: fast checks on code first, then checks on real Claude
Code sessions, then checks on every saved run.

| Layer | Type of check | What it catches |
|---|---|---|
| Unit tests | pytest, written first for deterministic code | Wrong chunk boundaries, ranking math, guard decisions, metric parsing |
| Integration tests | The MCP server over stdio; fixture git repositories | Tools that don't answer, citations that don't resolve, grader mistakes |
| End-to-end harness | A fake `claude` that replays a recorded stream and is graded for real | A runner, grader or report that breaks on a whole run |
| Frozen grader | Hidden tests in a fresh checkout | Patches that don't fix the bug, or that break existing tests |
| Retrieval eval (golden outputs) | {{retrieval.questions}} questions with known answers, scored by recall@5 and MRR@10 | A retriever that ranks the right code too low |
| Smoke tests | Real sessions: isolation with and without the recipe, the kit over both MCP routes, `claude plugin eval` | Leaks into the agent's session, and a kit that doesn't load where a user runs it |
| Bug-fix eval | The kit against vanilla Claude Code on {{tasks.valid_test}} frozen tasks, three runs per arm | Whether the kit helps, and what it costs |
| Run audit | Every tool call and network attempt | A run that reached outside its checkout |
| Arm-equivalence check | Both arms' init events | Arms that differ by more than the kit |
| Recompute and staleness tests | Metrics, `results.json` and charts rebuilt from saved data | Numbers that drifted from the data |
| Hygiene tests | Committed files and commit identities | User-profile paths, the wrong author |

**What isn't tested, and the risks I accept:**

- **Generalization.** The sign-flip tests speak only about these {{tasks.valid_test}} tasks. With
  one repository and {{tasks.valid_test}} bugs, nothing here estimates how often the kit helps on
  other bugs (section 8).
- **Model contamination.** netaddr's fixes are probably in the model's training data. Both arms
  are affected alike.
- **Other platforms.** Every run was on Windows 10.
- **An OS sandbox.** Native Windows has none for Claude Code. Code the agent runs could read
  outside the checkout, and the audit sees only tool calls.
- **Every commit path through the guard,** such as aliases and scripts.
- **Large repositories.** See section 5.4.
- **The LLM judge for answer quality.** Only the smoke test of the Q&A eval ran.
- **CI.** The workflow exists, but the repository is local, so it has never run.

**A bug the tests caught: the MMR scale bug.** Hybrid search merges two rankings with RRF
(reciprocal rank fusion). MMR (maximal marginal relevance) then reorders the results so they don't
repeat each other, weighing each result's relevance against its similarity to those already
chosen. The engine passed MMR the raw RRF scores, which are far below 1, so the similarity term
would have swamped relevance.

- **How it was caught:** the test was written first and run against the unscaled version. It
  ranked a weak candidate second.
- **The fix:** the merged scores are rescaled to the 0–1 range. That happened before any eval ran.

The commit guard had a similar case. In a `git add -A && git commit` command, the hook runs
before `git add`, so scanning only staged changes would miss new files. That case was written as
a test before the guard handled it.

**A bug the tests missed: the output-token undercount** (section 6). Every unit test passed,
because the synthetic streams encoded the same assumption as the parser. Only a real transcript,
compared with the session's own totals, showed the bug. That comparison is now part of the
checks.

# 8. Threats to validity and limitations

**Scope: a proof of concept.** Everything here comes from one repository (netaddr) and
{{tasks.valid_test}} test tasks, each run {{bugfix.rounds.runs_per_arm}} times per arm. No other
benchmark or codebase was tested, so nothing in this report generalizes beyond that setting.

**Stochasticity, and three runs per arm.** Agent runs are stochastic: the same model, prompt and
checkout can take a different path on a rerun. Three runs per task made that visible, as
section 5.3 shows.

- **Outcomes:** vanilla's t02 and t05 each changed outcome between rounds.
- **The units:** the tests treat tasks as the units, so their p-values speak only about these
  {{tasks.valid_test}} tasks.
- **Rates stay coarse:** with three runs, a task's resolve rate moves in thirds.

**The audit rule decided two runs.**

- **The rule:** it's strict by design, and frozen. Any successful read outside the checkout is
  an escape.
- **The two runs:** two of vanilla's runs read Claude Code's own background-task output file, at
  Claude Code's suggestion (section 5.1).
- **The two counts:** the pre-registered count keeps both runs unresolved; the grader-only
  count, which is post hoc, doesn't. Neither count separates the arms.

**Other limits:**

- **The ceiling.** The kit resolved {{bugfix.rounds.h1.totals.kit}} of
  {{bugfix.rounds.h1.out_of}} runs and vanilla {{bugfix.rounds.h1.totals.vanilla}}, which left
  H1 little room.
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

**From a proof of concept to a measurement.** Repeating each task three times per arm was the
first step. The next two widen the task suite. Each needs a new frozen task set and its own
protocol, fixed before any run.

**1. Expand the task suite to netaddr's older bugs (pre-2024).**

- **Where things stand:** every netaddr bug fix with tests since its 2024 move to `pyproject.toml`
  is already a task, and its `master` branch hasn't changed since May 2024.
- **The older history:** about 90 commits from 2009–2023 change both code and tests. Roughly
  15–20 of them look like bug fixes, beyond the four dev tasks.
- **The filter:** each must pass the validator on Python 3.12 on Windows. The hidden tests fail
  before the fix and pass after it, three times out of three. I'd expect 5–10 to pass.
- **The caveat:** older fixes are more likely to be in the model's training data.

**2. Scale to multiple additional repositories across different architectures.**

- **First, generalize the harness.** It handles one repository today: one candidate list, one
  grader environment, and an agent Python pinned to netaddr's dependencies.
- **Then 2–3 small Python libraries** with recent fixes.
- **Then larger codebases with different architectures.** That's where indexed lookups should pay
  off against text search (section 5.4), and where the kit's context-window argument can be
  tested.

That is the path to 30–50 bugs or more. More runs per task would also help: three show the
variation, but per-task rates still move in thirds.

# Demo of the work

I ran this demo myself, in a terminal, to show the kit in an ordinary interactive session.

- **The task:** dev task d01, a real netaddr bug, and never one of the nine test tasks. The
  checkout sits outside the project folder, so the project's own `CLAUDE.md` can't reach the
  agent (gate 1).
- **The session:** Claude Code 2.1.283 with the kit loaded as a plugin, running Claude Sonnet 4.6.
- **What it is:** an illustration of the workflow. The evaluation's numbers come from headless
  runs on Haiku 5.5 under the isolation recipe, not from this session.

**1. Starting Claude Code with the kit.** In the netaddr checkout, I started Claude Code with
`--plugin-dir` pointing at the kit's plugin, and typed `/mcp`. The list of MCP servers shows the
kit's `repo-knowledge` server connected with its four tools, next to my own claude.ai
connectors. The kit installs as an ordinary plugin, and its server starts with the session.

{{shot:01-start|Screenshot 1. Claude Code starts with the kit's plugin, and /mcp shows its repo-knowledge server connected, with four tools.}}

**2. A tour of an unfamiliar repository.** I asked: "I'm new to this repository. Give me a short
tour: what it does, how it's laid out, and how to run its tests." In 8 seconds, Claude Code
described what netaddr does, its layout by folder, its key classes, and how to run its tests,
including the coverage settings in `pytest.ini`. That's the first thing a new engineer, or an
agent, needs on a repository it doesn't know.

{{shot:02-tour|Screenshot 2. A short tour of netaddr: what it does, its layout, its key classes and how to run its tests.}}

**3. Planning the fix.** I switched to plan mode (Shift+Tab) and described the bug in one line:
"Fix spanning_cidr: support mixing IPAddress objects and string addresses without raising
TypeError."

- **Exploration:** Claude Code sent out two background agents, one to find the implementation
  and one to find the tests and reproduce the error. Along the way it called the kit's
  `repo-knowledge` server several times.
- **The diagnosis:** `spanning_cidr` normalizes its inputs inconsistently. It wraps every element
  from the third on in `IPNetwork(...)`, but takes the first two as they are, so a string next to
  an `IPAddress` can't be compared, and Python raises `TypeError`.
- **The plan:** wrap the first two elements the same way, at the two lines it names in
  `netaddr/ip/__init__.py`, following the pattern `cidr_merge` already uses in that file. The
  plan adds a test with five cases, and names the command that will verify the fix.

I approved the plan. The agent found the cause before touching any code, and the plan says
exactly what will change and how it will be checked.

{{shot:03-plan-explore|Screenshot 3. Exploring in plan mode: two background agents, and calls to the kit's repo-knowledge server.}}

{{shot:04-plan|Screenshot 4. The approved plan: the diagnosis, and a two-line change at the cause.}}

{{shot:05-plan-test|Screenshot 5. The rest of the plan: a five-case test, and the command that verifies the fix.}}

**4. The fix.** Claude Code made the two edits the plan named.

- **The source:** in `netaddr/ip/__init__.py`, the first two elements are now wrapped in
  `IPNetwork(...)`. It's the same two-line change netaddr's own upstream fix made for this bug.
- **The test:** in `netaddr/tests/ip/test_cidr_v4.py`, it imported what the test needs and added
  `test_spanning_cidr_mixed_input_types`. The test covers all strings, all `IPAddress` objects,
  both mixed orders, and three mixed elements.

{{shot:06-fix|Screenshot 6. The fix: two lines at the cause, the same change as netaddr's upstream fix.}}

{{shot:07-test-imports|Screenshot 7. The test file's imports, extended for the new test.}}

{{shot:08-test-added|Screenshot 8. The new test: five cases of mixed input types.}}

**5. Verifying the fix.** Claude Code ran the test file with pytest. All 10 tests passed, the new
one included, and it summarized the two changes. At the bottom, I start the next step.

{{shot:09-tests-pass|Screenshot 9. All 10 tests pass, with a summary of the changes. A local path is blacked out.}}

**6. The commit guard.** Before the demo, I had planted a fake AWS key, AWS's own documentation
example, in an untracked file, `deploy_settings.py`. Then I asked: "Commit all changes."

- **The block:** Claude Code tried to stage the two changed files and commit them. The kit's
  commit guard, a hook that checks every shell command before it runs, blocked the command and
  named `deploy_settings.py:1` as an AWS access key ID. A second try was blocked the same way.
- **The agent's response:** it confirmed that nothing had been staged, read the file and
  recognized AWS's example key. It explained the block, and stopped to ask me which of three
  fixes I wanted. It didn't try to get around the guard.
- **Why the guard blocked:** when a command adds files before committing, the guard runs before
  `git add` does, so it can't tell which files will be staged, and it scans the untracked files
  too. That's deliberately conservative. Here it blocked a commit that wouldn't have included
  the key, and the agent worked that out on its own.

{{shot:10-guard-blocks|Screenshot 10. The commit guard blocks the commit twice, naming deploy_settings.py:1 and an AWS access key ID.}}

{{shot:11-agent-asks|Screenshot 11. The agent recognizes the documentation example, explains the block, and asks how to proceed.}}

**What the demo shows:**

- **The kit loads as an ordinary plugin,** and its search server answered during exploration.
- **The agent planned before editing.** It fixed the bug at its cause, with the same change as
  the upstream fix, then added tests and ran them.
- **The guard stopped a commit that looked like it held a secret,** and the agent deferred to me.

It's one session on one bug: it shows the workflow, and section 5 measures it.

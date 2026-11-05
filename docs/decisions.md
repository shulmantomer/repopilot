# Architecture decision records

Short records of decisions that shape RepoPilot. Each has a context, the decision and its
consequences. A superseded record stays in place and is marked as such.

## ADR-001: Eval isolation recipe for the bug-fix eval
- **Date:** 2026-10-09
- **Status:** Accepted on 2026-10-10, as amended below. The Phase 1 smoke test reproduced 8 leaks
  without the recipe and closed every one of them with it (`docs/research/harness-smoke.md`).
- **Amendment (2026-10-10, Block 4).** The exact recipe is ADR-005. Changes from the proposal:
  - **Dropped `blockReadsOutsideWorkingDirectories`.** In dontAsk mode it denies
    `python -c "…"`. Reads outside the workspace stay blocked without it.
  - **User settings are excluded with `--restricted`.**
  - **New leak channels the test found, and how the recipe closes them:**
    - cross-session messaging (`ListAgents` and `SendMessage` are left out of `--tools`);
    - plugins synced from claude.ai and feature-flag experiments
      (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`);
    - subagents on other models (`CLAUDE_CODE_SUBAGENT_MODEL` with `_FORCE=1`);
    - the PowerShell tool (`CLAUDE_CODE_USE_POWERSHELL_TOOL=0`).
  - **The agent's Python is `.venv-agent`:** no pip, and a logging network guard.
  - **Corrected assumptions:**
    - a plain `claude -p` here started in default mode, not auto;
    - `cat` of a file outside the working directory is blocked by default.
- **Context:** By default, a `claude -p` run on the dev laptop loads several things the two
  eval arms must not share by accident, and diffing the runs' `init` events reveals almost none
  of them:
  - `CLAUDE.md` from the working directory and every parent directory, so any workspace inside
    this repo inherits its `CLAUDE.md`; the user-level `~/.claude/CLAUDE.md` loads too.
  - User settings: the default model, `effortLevel: xhigh`, and broad permission allow rules
    such as `PowerShell(pip *)`, which would let an agent download a netaddr release that
    already contains the fix.
  - Auto memory, and claude.ai MCP connectors.

  Two more leaks come from tools and git:
  - Claude Code's built-in read-only shell commands (`cat`, `grep`, `find`, read-only `git`)
    run without a prompt in every permission mode, even outside the working directory, unless
    `permissions.blockReadsOutsideWorkingDirectories` is set.
  - A `git worktree` shares refs and objects with the full clone, so `git log --all` shows the
    fix commit.
- **Decision:**
  1. Each task runs in its own clone containing only the base commit and its ancestors: pin the
     base to a ref in the local mirror, `git clone --no-local --single-branch --no-tags`,
     remove `origin`, set `core.autocrlf=false`.
  2. Both arms launch with the same environment allowlist and the same settings:
     `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, a pinned
     `CLAUDE_CODE_EFFORT_LEVEL`, `--settings` with
     `permissions.blockReadsOutsideWorkingDirectories: true`, an explicit `--tools` list (no
     WebFetch or WebSearch), `--model <full model id>`, `--strict-mcp-config`,
     `--no-session-persistence` and `--permission-mode dontAsk --permission-prompts none`.
     User settings are excluded with `--restricted` or `--setting-sources project,local`;
     the smoke test decides which.
  3. The arms differ only by `--plugin-dir` and the kit's `--mcp-config` (ADR-007).
  4. After each run, a deterministic audit of every tool call (paths and commands) marks the
     run invalid if it touched anything outside its task checkout.
- **Consequences:** Native Windows has no OS sandbox for Claude Code, so code the agent writes
  and runs (for example a test file) could still read any file. The audit and the invalid-run
  rule cover this, and the write-up states it as a limitation.

## ADR-002: No `--bare` for eval runs
- **Date:** 2026-10-09
- **Status:** Accepted
- **Context:** The Claude Code docs recommend `--bare` for scripted runs, because it skips hooks,
  plugins, MCP servers, `CLAUDE.md` and auto memory. But bare mode never reads OAuth or
  subscription credentials; it needs `ANTHROPIC_API_KEY` or an `apiKeyHelper`. This project runs
  on a Claude Pro subscription.
- **Decision:** Don't use `--bare`. Build isolation from the explicit flags in ADR-001.
- **Consequences:** More flags to get right, which is why ADR-001 needs an empirical check.
  Revisit only if the eval moves to API billing.

## ADR-003: No code from outside this repository
- **Date:** 2026-10-09
- **Status:** Accepted
- **Context:** The draft plan proposed porting RRF and MMR code from a different local project.
  Tomer confirmed that project is unrelated, and this project uses only paths inside its own
  repository.
- **Decision:** Implement BM25, RRF and (if the retrieval eval shows it helps) MMR here, from
  their papers, with unit tests.

## ADR-004: Which netaddr commits can become bug-fix tasks
- **Date:** 2026-10-09
- **Status:** Accepted
- **Context:** netaddr has about 10 bug-fix commits with tests after its 2024-01-03 move to
  `pyproject.toml`. Four of them encode a behaviour or API choice (an exception type, a new
  `expand=` argument), and none are left over for a dev split. What actually matters is that
  the base commit's tests run in the eval environment.
- **Decision:**
  - A commit is eligible if its base validates on Python 3.12 on Windows: the hidden
    FAIL_TO_PASS tests fail on the base, and the real fix passes both FAIL_TO_PASS and
    PASS_TO_PASS, 3 runs out of 3.
  - The ten post-2024 fixes form the test pool; 2–3 dev tasks come from the 2023 history.
  - A task with a behaviour or API choice must state the expected behaviour in its issue text,
    or it is excluded. Each task records `specified: yes/no`.
  - `10ac74778c` is excluded because it only deletes tests.
- **Amendment (2026-10-10, Block 2):** dev tasks may come from 2020–2023 history. The 2022–2023
  history is mostly features, with too few real fixes. The dev candidates are `2ce9c813f7`
  (2020), `606a44b62e` (2021), `c2b6491130` (2023) and `0df293285b` (2023).

## ADR-005: Exact isolation command line
- **Date:** 2026-10-09; filled in on 2026-10-10 (Block 4).
- **Status:** Accepted. The model ID is recorded in PROTOCOL amendment v2. The evidence is in
  `docs/research/harness-smoke.md` (run `20261010-162539-6019e9`), and the code is in
  `src/repopilot_eval/claude_cli.py` and `agentenv.py`.
- **Decision:** both arms run the following from the task's isolated checkout, with the prompt
  on stdin:
  ```text
  claude -p --output-format stream-json --verbose --model <model id> --max-turns 50
    --settings <run>/settings.json --effort medium --permission-mode dontAsk
    --permission-prompts none --strict-mcp-config --no-session-persistence
    --tools Bash,Read,Edit,Write,Glob,Grep,Agent,Skill,ToolSearch,TaskCreate,TaskGet,TaskList,TaskUpdate,TaskOutput,TaskStop
    --restricted
  ```
  The kit arm adds `--plugin-dir <kit>` and `--mcp-config <kit-mcp.json>`.
  - **Environment, built from an allowlist.**
    - **Kept:** the system variables in `agentenv.SYSTEM_ALLOWLIST`. Every other parent variable
      is dropped.
    - **PATH:** `.venv-agent\Scripts`, Git's `cmd` directory, then the Windows system
      directories.
    - **Set:** `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`,
      `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`, `CLAUDE_CODE_EFFORT_LEVEL=medium`,
      `CLAUDE_CODE_SUBAGENT_MODEL=<model id>`, `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`,
      `ENABLE_CLAUDEAI_MCP_SERVERS=false`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`,
      `DISABLE_AUTOUPDATER=1`, `CLAUDE_CODE_USE_POWERSHELL_TOOL=0`,
      `CLAUDE_CODE_GIT_BASH_PATH=<Git>\bin\bash.exe`, `REPOPILOT_PYTHON=<repo .venv python>`,
      and `RP_NETWORK_LOG=<run>/network.jsonl`.
  - **Settings, identical in both arms.**
    - **allow:** `Skill`, `Edit(./**)`, `Bash(python *)`, `Bash(pytest *)`, the read forms of
      git (`diff`, `status`, `log`, `show`), and `mcp__<kit server>`;
    - **deny:** `Bash(pip *)`, `Bash(curl *)`, `Bash(wget *)`;
    - `disableClaudeAiConnectors: true` and `syncClaudeAiPlugins: false`;
    - logging hooks for `InstructionsLoaded`, `SessionStart` and `PreToolUse`, which write to
      `<run>/hooks.jsonl` (`hook_log.py`).
  - **The agent's Python, `.venv-agent`:** the grader's pins, no pip, and a `sitecustomize`
    network guard that logs every attempt.
  - **Considered and not used:**
    - `permissions.blockReadsOutsideWorkingDirectories`: in dontAsk mode it denies
      `python -c "…"` as untraceable;
    - `--setting-sources project,local`: it passes too (confirmed by Tomer's rerun,
      `20261010-194746-a6dd4c`), but `--restricted` is stricter;
    - `--bare` (ADR-002).
- **Consequences:**
  - **The kit's design.** Its MCP server must be launched through `--mcp-config`, because a
    plugin's own `.mcp.json` server doesn't load under `--strict-mcp-config`. Its hooks must
    use the shell form (`"$REPOPILOT_PYTHON" …`), because exec form doesn't expand environment
    variables.
  - **The model ID.** It has to be one the pinned Claude Code recognizes: check stderr for
    `unrecognized_model` before amendment v2.
  - **Smoke-only flags.** `--max-budget-usd` is used only in the smoke test.

## ADR-006: The onboarding Q&A eval runs on `claude plugin eval`
- **Date:** 2026-10-09
- **Status:** Accepted by Tomer. Still needs a smoke check on native Windows (Phase 2).
- **Context:** `claude plugin eval` (Claude Code v2.1.269+) runs every case with and without the
  plugin. Each run gets a temporary home directory and config, with no user settings, `CLAUDE.md`
  or memory, and the case files are hidden from the agent. It supports `llm`, `regex` and
  `tool_used` graders and writes JSON results. It has no custom-code graders, so it can't run
  hidden tests, and it refuses shell access on native Windows, which has no sandbox backend.
- **Decision:**
  - Run the onboarding Q&A and LLM-judge eval with `claude plugin eval`, using the real MCP
    server (`--mocks off` or `--allow-real-servers`, plus
    `--allow-tools "mcp__plugin_repopilot_repo-knowledge__*"`), a pinned `--model` and
    `--judge-model`, `--output-dir` inside the repo, and `--no-publish`.
  - The bug-fix eval keeps a custom `claude -p` runner.
  - The judge is validated by comparing Tomer's blind grades with the `llm` grader verdicts.
- **Consequences:** This depends on an early-access command that Anthropic can switch off
  server-side. If the Phase 2 smoke check fails, the fallback is the custom runner.
- **Status note (2026-10-11): smoke-checked on native Windows, and it works.**
  - **The run:** run `20261011-152153-b5e531` ([results](../eval/qa/smoke/results/20261011-152153-b5e531.md);
    plan: `docs/plans/07-phase3-open-items.md`).
    - It ran one case (golden question g10) with 1 run per arm.
    - The real server ran with `--mocks off` and an `--allow-tools` grant.
    - A Bash scaffold cloned the local mirror into each run's empty workspace, with Git Bash
      first on PATH.
    - The judge was `claude-haiku-5-5`, and `--no-publish` was set.
  - **Results:** both arms scored 1.0 (Δ 0). The plugin's search was used, and the server's log
    shows its calls.
  - **The condition it ran under:** the kit can't receive its Python under `plugin eval`.
    - A run gets only an allowlisted environment, which withholds `REPOPILOT_PYTHON`.
    - The kit's fallback, `python3`, is only the Microsoft Store alias on this laptop.
    - So the smoke test ran a copy of the plugin, staged under `.work/`, whose `.mcp.json` and
      hooks name the Python directly. Every other file is byte-identical to `kit-v1`'s.
  - **What follows for a full Q&A eval:** it can run the same way, without touching `kit-v1`.
    A launcher that works without `REPOPILOT_PYTHON` is a kit change, and goes to Future Work.

## ADR-007: Identical prompts in both arms of the bug-fix eval
- **Date:** 2026-10-09
- **Status:** Accepted by Tomer.
- **Decision:** Both arms get the same issue text and the same flags. The kit has to activate
  itself, through SessionStart context, skill descriptions and its MCP tools.
- **Consequences:** Each run records kit-usage metrics (MCP calls, skill invocations), so
  "the kit was never used" can be told apart from "the kit didn't help".

## ADR-008: Grading rules for the bug-fix eval
- **Date:** 2026-10-10
- **Status:** Accepted. The plan is in `docs/plans/02-task-builder-grader.md`; points marked
  (Tomer) were his corrections before approval.
- **Context:** The grader must be trustworthy before any agent runs. A grader that passes
  flaky, unreproduced or tamperable tasks would make every eval number meaningless.
- **Decision:**
  1. **Test command.** Run the project's own command (bare `pytest` from the checkout root,
     doctests included) plus per-repo `pytest_args`. netaddr's are `--no-cov`, because commits
     before 2024-02-08 put `--cov` options in `pytest.ini`.
  2. **Outcomes.** Exact per-test outcomes come from a grading-only, stdlib-only pytest plugin.
     - Pass: `passed` and `xfailed`.
     - Neutral: `skipped`.
     - Fail: everything else, including a module that fails to collect or a missing test.
  3. **Fail fast (Tomer):** stop at base-1 when no hidden test fails. In the same spirit, stop
     at fix-1 when the real fix fails one of its hidden tests (skips allowed).
  4. **Hard 60 s limit per run (Tomer).** On timeout the whole process tree is killed and the
     task is invalid.
  5. **Strict FAIL_TO_PASS stability (Tomer):** any test that fails at base and passes with
     the fix in some runs must do so in all of them, or the whole task is invalid. A hidden
     test that changes outcome inside a phase stops validation at once.
  6. **Network blocked inside graded test processes (Tomer).** Every attempt is recorded.
     OS-level isolation is deferred to containerized runs.
  7. **The fix must not break tests outside the hidden files,** or the task is invalid.
  8. **Grading a patch** happens in a fresh isolated checkout:
     1. discard everything it changed under the test directories (tracked files restored,
        untracked files deleted, per Tomer's README clarification);
     2. undo its changes to `pytest.ini`, `tox.ini` and any `conftest.py`;
     3. add the hidden tests;
     4. run once.

     Resolved means every FAIL_TO_PASS and PASS_TO_PASS test passes.
  9. **Grader self-test on every valid task:**
     - the real fix must resolve;
     - an empty patch, a cheating `conftest.py` and a wrong fix must not.

     The wrong fix is another task's real fix. When none applies (t10's base already contains
     every other fix), it is a comment-only change to a file the real fix touches. Unit tests
     show the cheats would succeed without these protections.
- **Consequences:** Some tasks may be rejected for platform reasons, and that is reported, not
  forced through. Code a test spawns in a subprocess, or code in new modules outside the test
  directories, isn't covered by the network block or the cleanup. Phase 3's run audit has to
  watch for it.

## ADR-009: Issue texts and the leak check
- **Date:** 2026-10-10
- **Status:** Accepted. Tomer approved the plan (`docs/plans/03-issues-protocol-freeze.md`),
  every test task's issue text, and every acknowledged warning.
- **Context:** The agent sees only an issue text. For spec-risk tasks it must state the
  behaviour the hidden tests assert (ADR-004), without handing over the fix. And Claude, who
  writes the texts, knows the fix.
- **Decision:**
  1. **Format.** One `issue.md` per task, in a reporter's voice: a title, a description, a
     Python reproduction that uses the public API, the actual output at the base, and the
     expected behaviour. Spec-risk tasks state the exact contract the hidden tests check.
  2. **Verified reproductions.** `check-repro` runs every reproduction at the base and with the
     real fix, offline and with a 60 s limit. Both outputs are saved, sanitized, in
     `repro.json`, and they must differ. "Actual behaviour" is taken from that run.
  3. **Leak check.** `lint` compares each text with the task's own solution:
     - **errors, never waivable:** a commit SHA prefix of 7 or more hex characters, a GitHub
       reference, a copied line of the fix (20 or more characters), the fix commit's subject;
     - **warnings, fixed or acknowledged in `task.yaml` with a reason Tomer approves:**
       distinctive non-public identifiers from the lines the fix changes, new string literals,
       file and module names, hidden test names and lines, and a copied assignment value
       (`fix-expression`);
     - **info:** plain words from the fix, listed for the reviewer.
  4. **Review.** Tomer reviews every test task's text in `eval/tasks/REVIEW.md` and decides
     `specified`. Dev tasks need only the lint and the reproduction.
- **Consequences:**
  - The lint is a heuristic. It can miss a paraphrased hint and flag a harmless word, so human
    review is the final gate.
  - Four warnings were acknowledged:
    - t06 and t09 name the modules the hidden tests call;
    - d02 shows the only IPv6 loopback network (two warnings).
  - Spec-risk tasks carry more hints. `eval/PROTOCOL.md` lists this among the threats to
    validity.

## ADR-010: Pre-registration and the `tasks-v1` freeze
- **Date:** 2026-10-10
- **Status:** Accepted. Tomer approved the plan and chose the three run parameters below.
- **Context:** With 9 tasks and one run per arm, any freedom left after seeing results could
  decide the outcome: dropping a task, rewording an issue, changing a limit.
- **Decision:**
  1. **Protocol.** `eval/PROTOCOL.md` fixes the hypotheses, task set, arms, prompt, limits, run
     order, metrics and analysis, before the kit exists and before any agent run. Tomer's
     choices:
     - `--max-turns 50`;
     - effort `medium`;
     - a prompt that states the three rules the grader and the audit enforce: test changes are
       discarded, work stays inside the checkout, and changes stay uncommitted.
  2. **Manifest.** `freeze` refuses until every precondition holds. It then writes
     `eval/tasks/MANIFEST.sha256`, with the SHA-256 of every file under `eval/tasks/`, of
     `eval/candidates.yaml` and of `eval/envs/*`. `tests/test_frozen_tasks.py` re-checks it on
     every test run, locally and in CI.
  3. **Tag.** The freeze commit gets the annotated tag `tasks-v1`, whose message carries the
     manifest's hash. The tag never moves; a changed task set gets a new tag.
  4. **Amendments.** Changes to the protocol are dated amendments with an ADR, made before any
     results are seen. Amendment v2 is planned before the first test-task run: the Claude Code
     version, the model, the command line and the kit's tag.
  5. **No reformatting.** `eval/tasks` is excluded from ruff, because ruff formats Python
     blocks inside Markdown.
- **Consequences:**
  - Fixing a mistake later found in a frozen task costs a new tag and a reported change.
  - The manifest hashes bytes, so every file must already be in the form git checks out: LF for
    text, and raw bytes for the `-text` patches. This was checked before the freeze.

## ADR-011: The kit's architecture
- **Date:** 2026-10-10
- **Status:** Accepted as the design. Tomer made the choices below during Phase 2 planning
  (`docs/plans/05-phase2-kit.md`); the implementation follows in Phase 2's steps 2-5.
- **Context:** The kit must work inside the eval's recipe (ADR-005) and must activate itself,
  because both arms get the same prompt (ADR-007). It must also stay usable as a product in any
  repository.
- **Decision:**
  - **The MCP server, `repo-knowledge`,** is a standard-library JSON-RPC stdio server, with
    protocol-version negotiation and no `mcp` SDK. Claude Code 2.1.283 already accepted this
    style in the smoke test.
  - **Its tools are `search`, `find_symbol`, `related_tests` and `get_conventions`.** Each is
    marked to load up front (`_meta["anthropic/alwaysLoad"]`), so Claude sees them without a
    ToolSearch step.
  - **The index is built before a session and stored outside the workspace,** keyed by HEAD and
    the configuration. History only includes commits reachable from HEAD.
  - **Every text the kit shows Claude is repo-agnostic and versioned:** the server
    instructions, tool and skill descriptions, session context and reviewer prompt. A "kit lint"
    test runs the issue leak lint over all of them against every test task.
  - **No skill or subagent sets a `model` or `effort`** (PROTOCOL v1, section 3).
  - **D1: the commit guard is a Claude Code `PreToolUse` hook only,** not a git pre-commit
    hook. It fails closed.
- **Consequences:**
  - The server implements only the protocol subset Claude Code uses: initialize, tool listing
    and calls, ping, and errors for anything else.
  - Building the index is a setup step for the kit arm. PROTOCOL amendment v2 has to record that
    it doesn't count toward a run's 15 minutes.

## ADR-012: The retrieval golden set and its freeze
- **Date:** 2026-10-10
- **Status:** Accepted. Tomer approved the 25 questions; the set is frozen as `golden-v1`.
- **Context:** The kit's retrieval settings are chosen on a golden set (ADR-013). Questions about
  the bug-fix test tasks would tune the kit on test tasks, which PROTOCOL v1 forbids.
- **Decision:**
  1. **The set** asks about netaddr at master (`d340feab54`). Each target is either a line
    range, with the symbol or heading it must contain, or a commit. There are 25 questions:
    10 code, 4 tests, 5 docs, 4 history and 2 conventions.
  2. **`golden-check` enforces:**
     - targets exist and contain their symbol;
     - a commit target is an ancestor of `d340feab54` and is neither a test task's fix nor,
       by Tomer's rule from the review, a test task's base;
     - lines that a test-task fix last changed are flagged;
     - every question passes the issue leak lint against every test task.
  3. **Tomer reviewed** every question next to its target's lines (`eval/rag/REVIEW.md`).
  4. **The freeze:** the SHA-256 `f89d833de574880242fb20701f5fb1ce09f2abf64fedb8165966c9c91b64638a`
     is pinned in `tests/test_frozen_golden.py`, before any retriever runs on the set. A change
     needs `golden-v2` and an ADR.
- **Consequences:**
  - **25 questions is a small sample.** The eval reports results per category, and a difference
    of one or two questions is noise.
  - **Retrieval is tuned at master,** while the kit runs on older task bases.

## ADR-013: The kit searches with BM25
- **Date:** 2026-10-10
- **Status:** Accepted. The selection rule in the DEVLOG (Phase 2, step 2) decided it. The rule was
  fixed before any retriever ran on `golden-v1`. Tomer approved the outcome on 2026-10-10.
- **Context:**
  - **The candidates:**
    - `bm25`: Okapi, k1 = 1.2, b = 0.75;
    - `dense`: bge-small-en-v1.5 through fastembed 0.8.1, cosine similarity, with the model
      card's query instruction;
    - `hybrid`: RRF with k = 60 over 50 candidates per ranker;
    - `hybrid-mmr`: hybrid, then MMR with λ = 0.7.
  - **The rule:**
    - the highest recall@5 wins, and a tie goes to MRR@10;
    - a mode that needs embeddings must beat `bm25` by at least 2 questions, or `bm25` stays.
- **Results** on the 25 questions ([report](../eval/rag/results/bm25-dense-hybrid-hybrid-mmr.md)):

  | Mode | recall@5 | MRR@10 |
  |---|---|---|
  | bm25 | 0.80 (20) | 0.555 |
  | dense | 0.80 (20) | 0.639 |
  | hybrid | 0.84 (21) | 0.623 |
  | hybrid-mmr | 0.84 (21) | 0.587 |
- **Decision:**
  - **The default is `bm25`.** `hybrid` wins the ranking but beats `bm25` by one question, short
    of the bar of two.
  - **The kit's search needs only the standard library,** and its index builds in seconds.
  - **Dense retrieval stays as an opt-in** (`--mode hybrid` with an index built with vectors).
    It is tested, but the eval doesn't use it.
- **Consequences:**
  - **The kit arm's setup step** builds a BM25 index: no model download, no `fastembed`, and no
    network.
  - **The cost of embeddings:** 691 s to embed 1,759 chunks on the dev laptop, at up to 1.25 GB
    of memory. Every task base would pay that.
  - **Dense retrieval ranked first hits higher:** MRR 0.639 against 0.555.
    - In the top 5, it found three questions that BM25 missed (g04, g11, g21), and missed three
      that BM25 found (g03, g09, g25).
    - MRR wasn't the rule's criterion.
  - **Revisiting this** needs a new golden set (`golden-v2`) and a new ADR, never tuning on
    `golden-v1`.

## ADR-014: How the repo-knowledge server answers
- **Date:** 2026-10-10
- **Status:** Accepted; implemented in Phase 2, step 4 (`src/repopilot/`).
- **Context:**
  - **MCP has two eras.** The current revision, 2026-07-28, negotiates the version on every
    request. Revisions up to 2025-11-25 use an `initialize` handshake. A client that speaks both
    probes with `server/discover` and falls back to `initialize` on any other error.
  - **Startup timing:** Claude Code waits at most 5 s for a server whose configuration sets
    `alwaysLoad`. A tool's own `alwaysLoad` doesn't make startup wait.
  - **Edits during a session:** Claude edits files, so answers about the code can go stale.
- **Decision:**
  - **Handshake revisions only:** 2024-11-05 to 2025-11-25. The server echoes a supported
    version and answers others with 2025-11-25. `server/discover` gets "method not found", so a
    dual-era client falls back.
  - **The handshake first, the index later:** the server answers `initialize` and `tools/list`
    before its index is ready. The index loads in a background thread, and the first `search`
    waits for it.
  - **Only `search` reads the index,** which is of the last commit. It marks hits in files that
    have changed since.
  - **The other three tools read the working tree when they're called:** `find_symbol`,
    `related_tests` and `get_conventions`. They include new files that git doesn't ignore.
  - **Confinement:** every read goes through `inside()`. A path that resolves outside the
    root, through `..` or a link, is never read.
  - **Plain-text results,** a few KB each, well under the 10,000-token warning.
- **Consequences:**
  - **The kit arm's `--mcp-config` must set `"alwaysLoad": true`** on the server, so the tools
    are present in the first request.
  - **If Claude Code drops the handshake revisions,** the server needs the 2026-07-28
    behaviour. The kit smoke test logs what the client asked for.
  - **References and related tests are matched by name,** and the outputs say so.

## ADR-015: The plugin and its commit guard
- **Date:** 2026-10-10
- **Status:** Accepted; implemented in Phase 2, step 5 (`plugin/`).
- **Context:**
  - **How the eval loads the kit:** the kit arm loads the plugin with `--plugin-dir`. Under
    `--strict-mcp-config` the plugin's own `.mcp.json` doesn't load, so the server comes through
    `--mcp-config` (ADR-005).
  - **Two interpreters:** hooks run with `REPOPILOT_PYTHON`, the project's `.venv`. The task's
    tests need the agent's environment, which is the `python` on `PATH`.
  - **Hook limits:** a `PreToolUse` hook that times out doesn't block the call, and its `if`
    filter is best-effort.
- **Decision:**
  - **Skills:** `fix-issue`, `onboard` and `review`.
    - Their descriptions put the use case first.
    - None sets `model` or `effort`.
    - `fix-issue` is the workflow: reproduce, locate with the tools, find the related tests, a
      minimal fix plus a test, verify, check the diff, don't commit.
  - **The reviewer agent is read-only.** Its tools are Read, Grep, Glob and the `repo-knowledge`
    tools under both of their names: `mcp__repo-knowledge` (eval) and
    `mcp__plugin_repopilot_repo-knowledge` (plugin).
  - **The session context** is at most 10 lines: the four tools, the `fix-issue` skill, and the
    test command read from the project's config.
  - **The commit guard is a `PreToolUse` hook on Bash** (D1).
    - It finds `git commit` itself, including `git add … && git commit`, where nothing is staged
      yet when the hook runs.
    - It scans the lines being committed for keys, tokens, private keys and hard-coded
      credentials, with placeholders allowed. It never repeats a secret.
    - It runs the related tests with the `python` on `PATH`, within its own 120 s limit. The
      hook's own timeout is 300 s, and a hook that times out lets the commit through.
    - It exits 2 on a secret, a failing test, its own time limit or its own error. Without the
      `repopilot` package, it skips the tests; the secret scan still runs.
  - **The product route** is the plugin's `.mcp.json`. It runs
    `"${REPOPILOT_PYTHON:-python3}" -m repopilot serve` with `alwaysLoad`, and the server
    finds the repository from `CLAUDE_PROJECT_DIR` or its working directory.
  - **The kit lint** (`kit-lint`) checks every text the kit shows Claude against every test
    task. It also checks the frontmatter rules and the length limits.
- **Consequences:**
  - **A guard false positive blocks a commit.** The message says why, so Claude or the user can
    act on it.
  - **The product route needs the `repopilot` package** in `REPOPILOT_PYTHON`. The eval doesn't
    use that route, and no session has exercised it yet.

## ADR-016: The eval's Claude Code version, model handling and cost
- **Date:** 2026-10-11
- **Status:** Accepted. Tomer decided it on 2026-10-10 (Phase 3 planning).
- **Context:**
  - **Claude Code 2.1.283 doesn't recognize `claude-haiku-5-5`.** Its cost estimate has no price
    basis: $0.29 for the kit smoke run, against about $0.008 at list prices.
  - **What 2.1.283 assumes for the model:** a 200K context window and a 32K output cap. Haiku 5.5
    has 1M and 128K.
  - **What upgrading would bring:** releases from 2.1.293 recognize Haiku 5.5. But they also
    change how MCP stdio servers are negotiated (2.1.292) and fix two isolation gaps (2.1.290 and
    2.1.295).
  - **Updates:** a native install updates itself. `DISABLE_AUTOUPDATER` stops only the
    background check.
- **Decision:**
  - **Claude Code stays at 2.1.283** for the pilot and the test runs. Three things hold it there:
    - the recipe environment sets `DISABLE_UPDATES=1` in both arms;
    - Tomer's user settings set it too, since 2026-10-11, and `claude doctor` reports updates
      disabled;
    - the runner refuses to start a run unless `claude --version` prints 2.1.283.
  - **Cost is computed from the API's per-request token counts,** at the list prices read on
    2026-10-10.
    - Each request is priced on its own. Haiku 5.5's higher tier applies when the prompt (input,
      cache reads and cache writes) is over 100K tokens.
    - Claude Code's estimate and its `costBasis` are recorded, never used.
  - **Eval runs have no `--max-budget-usd`.** That cap would stop runs on Claude Code's unpriced
    estimate.
  - **Local LLMs are out of scope.**
- **Consequences:**
  - **Both arms run with 2.1.283's assumptions for the model:** compaction at a 200K window and a
    32K output cap. Amendment v2 records it.
  - **The two isolation gaps stay.** The audit flags their symptoms: tools outside `--tools`, and
    user messages that aren't tool results.
  - **Effort on Haiku 5.5 is `medium` either way,** since that is its API default. For Sonnet 5.5,
    whose default is `high`, this doesn't hold, which has to be checked before it is used.
  - **Tomer's own sessions don't update** until he removes the `env` entry.

## ADR-017: The eval runner's audit and metrics
- **Date:** 2026-10-11
- **Status:** Accepted; implemented in Phase 3, step 1 (`src/repopilot_eval/`). Amendment v2 cites
  it for the definitions.
- **Context:**
  - **PROTOCOL v1 names the metrics and the audit's purpose,** but not how each is computed.
  - **stream-json's `assistant` events carry the usage of when each message started.** The input
    side is final there; the output count isn't. For the kit smoke run, those events add up to 19
    output tokens, against 1,658 in the result event.
- **Decision:**
  - **Eval runs pass `--include-partial-messages`** in both arms. It changes only the output
    format. The main session's last `message_delta` then gives each request's final output
    count.
    - Subagents' requests get no stream events. They keep their snapshot and are counted as
      inexact.
    - Claude Code's own `modelUsage` totals are recorded beside ours.
  - **A request is a unique assistant message id,** counted once. Cost is computed per request
    (ADR-016).
  - **The first edit** is the first Edit, Write or NotebookEdit call that succeeded.
    - "Files read before the first edit" counts distinct paths of successful Read calls before
      it.
    - Edits made through Bash aren't seen.
  - **End states:**
    - `completed`;
    - `max_turns`;
    - `wall_clock`, where the runner killed the process tree;
    - `infra`: an API error status, a usage limit, an auth failure, or an end before the first
      tool call with no result;
    - `error`: the session failed on its own.

    Only `infra` gets the one rerun.
  - **The audit:**
    - **Violations:** a file tool that succeeded on a path outside the checkout, and any attempt
      the network guard logged. A violation makes the run unresolved.
    - **Listed as blocked:** denied or failed attempts.
    - **Listed for review:** Bash commands naming paths or URLs outside the checkout, tools
      outside `--tools`, and user messages that aren't tool results.
  - **Resolved** means the frozen grader resolved the patch, the audit found no violation, and
    the end state isn't `infra`.
  - **The report** counts each run's latest attempt.
- **Consequences:**
  - **Transcripts grow** with partial messages. The committed copy is gzipped and sanitized
    event by event; the raw one stays in `.work`.
  - **Subagent-heavy runs undercount output tokens** a little, and their metrics say how many
    requests are inexact.

## ADR-018: PROTOCOL amendment v2: the model and the kit under test
- **Date:** 2026-10-11
- **Status:** Accepted. Tomer approved amendment v2 as final on 2026-10-11, before any test-task
  run.
- **Context:** The dev pilot (`eval/runs/pilot-haiku`, `claude-haiku-5-5`) resolved all 4 dev
  tasks in both arms.
  - **The kit:** it was used in every kit run, and it doubled the median turns and cost.
  - **The headroom rule** (pre-declared): it triggered at this ceiling.
- **Decision (Tomer, after the pilot):**
  - **No Sonnet run set.** At the ceiling, a stronger model can only also resolve all four.
  - **The model is `claude-haiku-5-5`.** It resolved every dev task at the lowest cost, and as the
    weakest supported model it leaves the most headroom on the test tasks.
  - **The kit is tagged as it ran:** `kit-v1`, an annotated local tag at `535c3ebd06`. Its kit
    trees equal the pilot's. Trimming the workflow to these easy dev tasks would tune it to the
    wrong tasks.
  - **The rest of the amendment** comes from ADR-016 (the environment and cost) and ADR-017 (the
    runner's definitions).
- **Consequences:**
  - **Test runs still need Tomer's OK:** 9 tasks × 2 arms = 18 runs.
  - **The runner must check the run set:** a test run set must run on `kit-v1`'s trees and on
    the model named in v2.
  - **The headroom is unknown:** if Haiku reaches the ceiling on test tasks as well, H1 can't
    separate the arms. H2's cost and turn comparisons still can.

## ADR-019: Repeated rounds on the test tasks, as a pre-registered follow-up
- **Date:** 2026-10-11
- **Status:** Accepted. Tomer chose two new rounds on 2026-10-11, before any of them ran.
- **Context:**
  - With one run per task in each arm (PROTOCOL v1, section 5), the eval can't separate a real
    difference from run-to-run variation.
  - After round 1, Tomer asked for more runs per arm: 3 per arm per task in all, so 36 new runs.
  - PROTOCOL section 10 allows amendments only before any test-task result is seen, and round
    1's results had been seen.
- **Decision:**
  - **A follow-up protocol, not an amendment:** `eval/PROTOCOL-rounds.md`.
    - It says what was seen when it was written, and fixes the rounds and the analysis.
    - It's committed before any new run. The runner refuses rounds 2 and 3 unless it is
      committed and unchanged.
  - **Each round is a run set** (`test-haiku-r2`, `test-haiku-r3`), so the runner, the grader,
    the audit and the reports work unchanged. Round 1 is `test-haiku`.
  - **The order:** round 2 reverses round 1's arm order in every task, and round 3 repeats it.
    In the new rounds, each arm goes first once per task, so neither arm always runs first if
    conditions drift within a pair.
  - **Round 1 is pooled,** with the new rounds also reported alone as a check:
    - it ran under the same pinned conditions;
    - the rounds were added because one run can't measure variation, not because of the
      direction of round 1's result;
    - their number was fixed before any new run, with no stopping rule.
  - **The test:** an exact sign-flip test over tasks.
    - Tasks, not runs, are the units, because the runs of one task aren't independent.
    - It needs no distributional assumption. With 9 tasks it reaches p = 2/512 when every task
      points the same way, and one task alone can't reach significance.
    - Holm's method adjusts the five H2 metrics.
- **Consequences:**
  - The write-up reports three runs per arm, with the tests. Round 1's own report stays as it
    was.
  - Round 1 resolved 17 of 18 runs. At that ceiling, H1's test will likely stay inconclusive;
    measuring H1 needs more bugs, and harder ones (the next plan).

## ADR-020: Eval v2, a size ladder of larger repositories, one repository at a time
- **Date:** 2026-11-03
- **Status:** Accepted. Tomer chose the repos, the budget and the order on 2026-11-03
  (`docs/plans/10-eval-v2-size-ladder.md`).
- **Context:**
  - netaddr has about 7k source lines. In a repo that small, grep and reading files are enough,
    so the PoC can't say whether the kit helps where it is meant to: in large codebases.
  - The model under test, `claude-haiku-5-5`, has a June 2026 training data cutoff (Anthropic's
    models overview, checked 2026-11-03). Fixes from before then may be in its training data.
- **Decision:**
  - **Repos, by source lines at HEAD:** astroid (31k), mypy (116k), sympy (528k), with netaddr
    (7k) as the smallest rung.
    - **sphinx was dropped:** it has only 2 fixes with tests since 2026-07-01.
    - **mypy over sqlalchemy and pylint:** it sits evenly between astroid and sympy.
  - **Tasks come only from fixes authored on or after 2026-07-01,** which also keeps them out of
    SWE-bench.
  - **Budget:** 6 test tasks per repo, 2 arms and 3 rounds, so 36 runs per repo, 108 in all.
    - Each repo's test tasks are drawn from its valid test pool with a fixed seed, so the six
      aren't hand-picked.
  - **One repo at a time:** astroid end to end (tasks, runs, results), then mypy, then sympy.
    - `eval/PROTOCOL-v2.md` fixes the hypotheses and the analysis for all three before any
      astroid run, so astroid's results can't shape the later rounds.
  - **The harness reads each repo's settings from its own candidates file**
    (`eval/candidates-<repo>.yaml`), with its own task folder (`eval/tasks-<repo>/`).
    - The settings: the test scope, the timeout, the requirements, the agent's venv, the patch
      excludes and the smoke test's package.
    - netaddr's files stay as frozen; the new keys' defaults are its v1 behaviour.
  - **Graded runs on large repos collect only the hidden test files** (`test_scope:
    hidden_files`).
    - Validation and grading use the same scope, so FAIL_TO_PASS and PASS_TO_PASS stay
      consistent.
- **Consequences:**
  - **PASS_TO_PASS covers only the hidden test files.** A patch that breaks a test elsewhere
    can still resolve; netaddr's full-suite grading caught that, and the write-up must say so.
  - **The kit is unchanged for astroid:** its index builds in 3.9 s. Step 3 of the plan is
    revisited for mypy and sympy.

## ADR-021: kit-v1.1, the kit at sympy's scale and with mypy's data-driven tests
- **Date:** 2026-11-04
- **Status:** Accepted. Tomer chose on 2026-11-03 to build it before any eval v2 run, and to
  include mypy's tests (`docs/plans/11-kit-v1.1.md`).
- **Context:**
  - **Measured at each repo's HEAD, `kit-v1` was too slow above astroid's size.** On sympy:
    - the server's first search waited 36 s for the engine;
    - `find_symbol` took 44 s;
    - `related_tests` took 16 s.
  - **Where the time went:**
    - every server start tokenized all 105k chunks again for BM25;
    - every `find_symbol` and `related_tests` call parsed and walked all 1,608 Python files.
  - **mypy's tests are mostly data-driven:** 12,475 `[case name]` sections in 273 `*.test` files.
    The kit skipped them, so `related_tests` found nothing for mypy's code.
- **Decision:**
  - **BM25 statistics saved at index time** (index format 2): the postings as flat arrays, which
    the server loads instead of tokenizing.
  - **Per-file facts:** one pass per Python file gives its definitions, the lines of each name
    as a name, attribute or import, and its tests with the names they use.
    - They are cached by (mtime, size), so the tools still follow edits.
    - `python -m repopilot index` saves them with each file's stat; the server uses them while
      the file is unchanged.
  - **A text pre-filter:** a file is read for a name only if its text contains the name. It is
    exact: a file that never spells a name can't define or use it, which a test checks.
  - **`gc.freeze()` after the engine loads.** Without it, every full garbage collection rescans
    the engine's millions of objects, which made the other tools 3–5 times slower in the
    server than in a fresh process.
  - **Data-driven cases (`repopilot.cases`):**
    - `*.test` files under a `test-data`/`testdata` folder are tests, and each case is one
      search chunk.
    - `related_tests` lists the cases that mention a name, with pytest node ids. Each node id
      comes from the suite that collects the file, read statically from the suite's `files`.
    - For a source file, `related_tests` says where the cases are and how to find them.
- **Verification:**
  - **Equivalence:** `kit-equivalence` drives the real server with fixed calls written before
    the change (`eval/kit-equivalence/calls.yaml`), on each repo's HEAD
    (`eval/kit-equivalence/results/`).
    - netaddr, astroid and sympy: all 21 outputs are byte-identical to `kit-v1`'s.
    - mypy: 4 of 7 differ, all because of the cases.
      - An error-message search now ranks matching cases first.
      - `related_tests` adds the cases and the pointer to them.
      - A code-only search returns the same code hits, in a different order: the cases join
        BM25's corpus statistics, which shifts term weights a little. This happens only in a
        repository with `[case` files.
  - **Speed, through the server** (v1 → v1.1):

    | | sympy | mypy |
    |---|---|---|
    | server ready (first search) | 36 → 1.9 s | 17 → 2.2 s |
    | `find_symbol` | 44 / 18 → 3.9 / 1.8 s | 12 / 6 → 0.5 / 0.7 s |
    | `related_tests` (path / name) | 16 / 12 → 4.5 / 0.5 s | 1.6 / 3.2 → 2.6 / 1.2 s |

  - **mypy's node ids:**
    - 268 of the 273 data files map to a suite. The other 5 are added to suites only under
      Python-version conditions, so they are listed without a command.
    - One generated node id from each of the 34 suites (seeded draw) ran in mypy's own pytest:
      - 30 passed and 2 were skipped by mypy;
      - 2 failed for this laptop, not for the id: they are mypyc tests that compile a C
        extension, and the old Visual Studio 14 compiler here fails that step.
- **Consequences:**
  - **The index build takes longer:** 128 s on sympy, against 37 s. It happens before the
    clock starts (amendment v2, item 4), and the runner allows 600 s.
  - **The tag is `kit-v1.1`.** All three eval v2 repos run on it. netaddr's results stay on
    `kit-v1`, and the two kits give identical outputs on netaddr.
  - **The eval harness still has to map hidden `*.test` files to node ids** before mypy's tasks
    can be graded. That is mypy-rung work, not part of the kit.

## ADR-022: mypy's rung: data-driven grading and a 900 s run limit (PROTOCOL-v2 amendment 1)
- **Date:** 2026-11-05
- **Status:** Accepted. Tomer approved amendment 1 of `eval/PROTOCOL-v2.md` on 2026-11-05,
  before mypy's first run.
- **Context:**
  - **Most of mypy's hidden tests are `[case]` sections in `test-data/unit/*.test`.** pytest
    collects them through suite classes, so a test id starts with the suite module, not the
    data file.
  - **The grader collected and matched hidden tests by file path.** A hidden data file would
    have collected nothing and matched no test.
  - **One data file can hold about 1,000 cases,** and the grader runs a hidden file whole.
- **Decision:**
  - **`validate.hidden_selectors`:**
    - turns each hidden `*.test` file into its suite's node prefix
      (`<module>::<Suite>::<file>`), with `repopilot.cases.suites`, the mapping the kit's
      `related_tests` uses;
    - drops non-Python hidden files that no suite collects, such as stub fixtures.
  - **`grading.is_hidden`:** a test is hidden when its file is hidden, or when its id starts
    with a hidden node prefix.
  - **No change without data files:** netaddr and astroid have none, so their selectors are
    their test files, unchanged.
  - **mypy's per-run limit is 900 s,** set when its candidates file was written.
- **Consequences:**
  - **The grader depends on the kit's mapping code.** It's tagged `kit-v1.1` and unit-tested,
    and it's static, with no model in the loop.
  - **The 900 s limit shaped mypy's valid pool:** t12 is valid because of it, though it wasn't
    drawn. The drawn tasks' runs take at most 70 s.
  - **PROTOCOL-v2 section 4 said 300 s for every rung,** hence amendment 1.

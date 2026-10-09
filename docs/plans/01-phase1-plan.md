> **Status:** approved by Tomer on 2026-10-09. Written in plan mode and copied here verbatim,
> except for small edits for publication: references to locations outside this repository and
> to personal settings were replaced with descriptions, the isolation ADR number was corrected
> to ADR-001 (see [docs/decisions.md](../decisions.md)), and the local system interpreter's
> name was replaced with the project's standard Python wording.

# RepoPilot: review of the draft plan + Phase 1 plan

## Context

Tomer is building RepoPilot, a Claude Code kit that makes Claude act like an engineer who already knows a repo. It has three parts:
- an MCP server ("repo-knowledge") doing hybrid RAG over code, docs and git history;
- a plugin with skills, a read-only reviewer and a commit guard;
- evals that prove or disprove the kit's value, plus a SWE-bench-style bug-fix eval on netaddr.

Constraints: Windows 10, no GPU, Claude Pro (so few, cheap runs), and a public repo with CI. Everything uses Tomer's identity and paths inside `C:\repopilot` only. He asked for a critical review of the earlier draft and a concrete plan for **Phase 1 only**, with no code yet.

**What I found (verified 2026-10-09):**
- **Project folder:** `C:\repopilot` is empty and not a git repo.
- **The draft:** `docs/plans/00-initial-plan.md` doesn't exist. The draft is in Claude Code's plan-mode folder, outside this repository (now copied to [00-initial-plan.md](00-initial-plan.md)).
- **Python:** `py -3.12` is CPython 3.12. The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter.
- **Shell:** bare `bash` resolves to `System32\bash.exe`, which is **WSL**, not Git Bash.
- **git:** version 2.53, with `core.autocrlf=true` set both globally and system-wide. The global identity is Tomer.
- **Other tools:** Claude Code is 2.1.283 (native install). `gh` 2.98 is logged in as `shulmantomer` with `repo` and `workflow` scopes. `uv` is not installed.
- **User-level Claude config that would leak into both eval arms:**
  - `~/.claude/CLAUDE.md` (personal instructions);
  - `settings.json` (`model: claude-opus-4-7`, `effortLevel: xhigh`, `autoUpdatesChannel: latest`);
  - broad allow rules in user `settings.local.json`, e.g. `PowerShell(pip *)` and `Bash(python -c ' *)`.

**Sources checked:**
- Claude Code docs: cli-reference, headless, hooks, plugins-reference, memory, permissions, env-vars, plugin-evals.
- netaddr: the GitHub API, via `gh`.

**Decisions Tomer made in this session:**
- **Q1, GitHub:** publish as public `shulmantomer/repopilot`. I still get a final OK right before creating the repo.
- **Q2, the draft:** the code the draft borrowed from a different project is dropped completely. Only that reference is removed from the public draft copy.
- **Q3, Q&A eval:** the onboarding Q&A and LLM-judge eval runs on `claude plugin eval`. A custom `claude -p` runner is built only for the bug-fix eval.
- **Q4, kit trigger:** both arms get the **identical prompt**, so the kit has to activate itself.

**How the paths rule is applied:** some tools write temp files outside the project (the `claude plugin eval` workspaces in `%TEMP%`, Claude's own session files). Everything we keep (logs, results, reports) is written inside `C:\repopilot`, and sanitized before it's committed.

---

## 1. Review of the draft

### What holds up (verified)
- **netaddr facts are right.**
  - 811 commits on `master`; the last one is `d340feab54` (2024-05-29).
  - The pyproject migration is `095b0af936` (2024-01-03).
  - All 11 SHAs in the draft exist and have the stated subjects and files.
  - 34 test files live in `netaddr/tests/`. Dev requirements pin `pytest==7.4.4`. The license is BSD-style.
- **All CLI flags in the draft exist** in v2.1.283: `--permission-prompts none` (since v2.1.259), `--strict-mcp-config`, `--plugin-dir`, `--output-format stream-json --verbose`, `--json-schema`, `--permission-mode acceptEdits`. I doubted `--permission-prompts` before checking; the docs proved the draft right.
- **Plugin layout is right:** `.claude-plugin/plugin.json`, `skills/<name>/SKILL.md`, `agents/*.md`, `hooks/hooks.json` (with a top-level `"hooks"` wrapper), and `.mcp.json`.
- **Hook behaviour is right:** a PreToolUse hook that exits with code 2 blocks the tool call, and Claude sees the hook's stderr.

### Wrong: would invalidate results or break things
1. **The eval arms are not isolated, and diffing the `init` events cannot detect these leaks.**
   - (a) `CLAUDE.md` loads from the working directory **and every parent directory**. Any eval workspace under `C:\repopilot` would inherit RepoPilot's own `CLAUDE.md`. `~/.claude/CLAUDE.md` also loads.
   - (b) User settings apply to both arms. `effortLevel: xhigh` is an uncontrolled variable that also burns Pro quota. Allow rules like `PowerShell(pip *)` would let an agent run `pip download netaddr==1.3.0`, which contains the fix.
   - (c) Claude Code's built-in read-only commands (`cat`, `grep`, `find`, read-only `git`) run **without a prompt in every mode, even outside the working directory**. The only way to fence them is `permissions.blockReadsOutsideWorkingDirectories`. Without it, the hidden tests, gold patches and netaddr mirror stored under the project are readable.
   - (d) `git worktree` shares refs and objects with the full clone, so `git log --all` shows the fix commit in both arms. The draft's "ancestors only" rule protects RepoPilot's index, not git itself.
   - (e) Auto memory is on by default, and the draft never removes WebFetch or WebSearch.
   - **Fix (ADR-001):**
     - Give each task its own single-branch clone that contains only the base commit and its ancestors, with no tags and no remote.
     - Run every agent with: `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, `CLAUDE_CODE_EFFORT_LEVEL`, `--settings` setting `blockReadsOutsideWorkingDirectories`, an explicit `--tools` list, `--model <full id>`, `--strict-mcp-config`, `--no-session-persistence`, `--permission-mode dontAsk --permission-prompts none`.
     - Exclude user settings with either `--restricted` (which the docs describe for "evaluation harness… on a shared machine") or `--setting-sources project,local`.
     - Launch the child process with an allowlisted environment.
     - Audit every tool call after the run.
     - Prove the recipe with a canary test in phase 1.
2. **`--bare` can't be used on Pro.** It is the docs' recommended mode for scripts, but it never reads the subscription login and needs an API key. Isolation has to come from the explicit flags in item 1.
3. **The draft ports retrieval code from a different project outside this repository**; Tomer confirmed it's unrelated. Drop it, and implement RRF (and MMR, if the RAG eval shows it helps) from their papers, with unit tests.
4. **Launching Python from hooks and the MCP server isn't portable.** `py` exists only on Windows, bare `python` is not guaranteed to be Python >= 3.12 (the project runs everything via the venv interpreter), and `bash` here is WSL. A kit meant for any team needs one launcher rule (decision D2).
5. **The commit guard can fail open.** A PreToolUse command hook that **times out does not block** the commit; the default timeout is 600 s. The guard must time-box its own test run and exit 2 on timeout or error. It should filter with `"if": "Bash(git commit *)"` and parse the command, rather than matching a substring.

### Risky
6. **Ceiling effect.** The test pool is about 10 tiny fixes (1–17 changed lines), most likely in the model's training data. Both arms may resolve almost all of them, which makes the headline number a tie.
   - Pre-register process metrics: correct file localized, files read before the first edit, turns, tokens, cost, wall time, MCP use.
   - A pilot on dev tasks chooses between Sonnet and Haiku.
   - "No improvement" is a valid, reportable result.
7. **The task pool is thinner than it looks.** Only about 10 bug-fix commits come after 2024-01-03 (the table below); the rest are docs, releases and refactors. Four of them encode a behaviour or API choice, and the draft has no room for a dev split.
   - Write those four issues so they state the expected behaviour, or exclude them.
   - Take 2–3 dev tasks from 2023 history.
   - Replace the rule "commits after 2024-01-03 only" with "the base commit must validate on py3.12 on Windows".

   | commit | fix | source issue | spec risk |
   |---|---|---|---|
   | 75dfc480c0 | IPv6 + ZEROFILL regression | #383 | low |
   | 2c89b344a8 | NOHOST on IPNetwork copy constructor | #374 | low |
   | 47a63be558 | IPNetwork in IPRange false negatives | — | low |
   | c6996d82c5 | EUI dialect on copy-construction | #250 | low |
   | 5c64b69bd2 | IPNetwork slicing edge cases | — | low |
   | 445c3141eb | `valid_ipv4/6('')` returns False | #155 | medium (behaviour choice; edits existing tests) |
   | bf36065b72 | `valid_ipN` raises TypeError on non-str | — | high (exception type) |
   | 3644adaa75 | reject IPv4 leading zeros in INET_PTON | — | high (policy; touches the OSX test) |
   | cd351598e5 | `fbsocket.inet_pton` exception types | — | high (exception types) |
   | d2f5d054c4 | IPNetwork partial addresses, new `expand=` argument | — | high (new API) |

   `10ac74778c` stays excluded because it only deletes tests.
8. **The kit could overfit to the test tasks.** The draft's Phase 2 says "iterate the skills on what fails" on netaddr. If that touches test tasks, the result is contaminated.
   - Iterate only on dev tasks.
   - Before any test-task run, tag the kit as `kit-v1` and hash the task set.
   - Randomize, with a recorded seed, which arm runs first for each task.
9. **The grader has several traps.**
   - netaddr's `pytest.ini` adds `--doctest-modules --doctest-glob="*.rst"`, so run explicit test node IDs rather than bare `pytest`.
   - Reset test files to the base version before applying the hidden tests.
   - Grade in a fresh clone, starting from the agent's saved diff (including new files).
   - Run each configuration 3 times to catch flaky tests.
   - Validate on Windows, because the `inet_pton`/`fbsocket` code paths differ by platform.
10. **CRLF.** `autocrlf=true` is set on this machine. netaddr has used `* -text` since 2020; its own comment says CRLF conversion "breaks tests". Still, force `core.autocrlf=false` in every clone. RepoPilot needs a `.gitattributes` so fixtures and patches are byte-identical on Windows and Linux CI.
11. **Public repo plus "reproduce from saved logs".** Stream-json logs and tracebacks contain absolute paths under the Windows profile, which include the account name. This needs:
    - a sanitizer;
    - a test that fails if any tracked file contains the home path;
    - a report that CI regenerates from the sanitized logs.
12. **Judge and RAG bias.**
    - Judge: Tomer grades blind, before seeing any judge verdict. The judge prompt is frozen before agreement is computed. Report raw agreement and every disagreement; kappa is unstable at n≈12.
    - RAG: freeze the golden set before the retriever ever runs. Define relevance precisely: same file with an overlapping line range, or the exact commit SHA.

### Missing
13. **`claude plugin eval`** is an official command (v2.1.269+). Its own docs show it runs each case with and without the plugin, which is exactly the two-arm design the draft hand-builds.
    - **What it gives:** a temp home directory and config (no user settings, `CLAUDE.md` or memory), case files hidden from the agent, 3 runs per arm, `llm`/`regex`/`tool_used` graders, and JSON results.
    - **Its limits:** it has no custom-code graders, so it can't run hidden tests. It also refuses Bash/PowerShell grants on native Windows, because there is no sandbox backend.
    - **Consequence:** it fits the onboarding Q&A and judge eval, but not the bug-fix eval. **Adopted for Q&A (Q3).** Run it with:
      - `--mocks off` (or `--allow-real-servers`) plus `--allow-tools "mcp__plugin_repopilot_repo-knowledge__*"`, so the real MCP server runs;
      - a pinned `--model` and `--judge-model`;
      - `--output-dir` inside the project;
      - `--no-publish`. It publishes the report to claude.ai by default when run from a terminal.
    - **Check needed:** confirm it works on native Windows with a stdio Python MCP server (Phase 2).
    - **Judge validation:** compare Tomer's blind grades against the `llm` grader verdicts in `aggregate-result.json`.
14. **Built-in run gates.** Use `claude plugin validate --strict` in CI. Use `InstructionsLoaded` hooks and `--include-hook-events` for run audits. Use `init.plugins`, `plugin_errors` and `mcp_servers` as fail-fast checks.
15. **Pre-registration.** Commit `eval/PROTOCOL.md` before any agent run.
16. **Licensing.** The tasks embed netaddr code (BSD-style), so add a NOTICE. RepoPilot needs its own LICENSE (MIT unless Tomer prefers another).
17. **Identity.** Set a repo-local git identity, because the laptop is shared. Confirm the GitHub account before publishing anything, since that is outward-facing.

---

## 2. Phase 1 plan

**Goal:** by the end of Phase 1, three things are proven or frozen. No kit code is written; that starts in phase 2.
1. The grader works on real netaddr tasks.
2. The task set and the eval protocol are frozen.
3. The isolation recipe works on this machine.

**Process for every block:**
1. Plan mode, then Tomer approves.
2. The plan is copied to `docs/plans/NN-*.md`.
3. Tests come first for deterministic code.
4. Implement, then verify.
5. Write a `docs/DEVLOG.md` entry: Tomer's prompt verbatim, what Claude did, what went wrong and how it was caught, and the decisions made.

### Block 0: Bootstrap (~45 min)
1. **Repository setup.**
   - `git init -b main`.
   - Repo-local config: `user.name "Tomer Shulman"`, `user.email tshulman5@gmail.com`, `core.autocrlf false`.
   - `.gitattributes` with `* text=auto eol=lf` and `*.patch -text`.
   - `.gitignore` covering `.venv*/`, `.work/` (mirror, checkouts, raw logs), caches and `.repopilot/`.
2. **Starter files:**
   - `README.md` (stub) and `LICENSE` (MIT);
   - `pyproject.toml`: Python >= 3.12; runtime dependency `pyyaml`; dev dependencies `pytest` and `ruff`.
3. **Project `CLAUDE.md` (the rules for building RepoPilot):**
   - use `py -3.12` or `.venv\Scripts\python`, never bare `python` or `bash`;
   - tests come first for deterministic code;
   - write a DEVLOG entry after every block;
   - use only Tomer's identity and only paths inside the project;
   - never start agent eval runs without Tomer's OK;
   - `eval/tasks` is frozen after `tasks-v1`.
4. **Copies of the plans.**
   - `docs/plans/00-initial-plan.md`: the draft, verbatim, with a header noting where it came from. The reference to the other project is replaced by "[removed: referred to a different project]", and the Context section's first paragraph was shortened.
   - `docs/plans/01-phase1-plan.md`: this plan.
5. **Decision log.** `docs/decisions.md` with ADR-001 to ADR-004, taken from the review above (isolation, no `--bare`, no outside code, task-pool rule).
6. **Dev environment.** `py -3.12 -m venv .venv`, then `.venv\Scripts\python -m pip install -e .[dev]`.
7. **CI.** `.github/workflows/ci.yml` runs ruff and `pytest -m "not network"` on ubuntu-latest and windows-latest with Python 3.12.
8. **Guard test.** `tests/test_repo_hygiene.py` fails if any tracked file contains `Path.home()` (in backslash or forward-slash form) or an author other than Tomer.
9. **Publish.**
   - Confirm `gh auth status` still shows `shulmantomer`.
   - Get Tomer's explicit OK at that moment.
   - `gh repo create shulmantomer/repopilot --public --source . --push`.
   - CI must be green.
10. **First DEVLOG entry:** this planning session. It records:
    - the draft was found outside `docs/`;
    - the facts that were verified;
    - my wrong doubt about `--permission-prompts`;
    - the decisions made.

### Block 1: Verified-facts file and the netaddr mirror (~30 min)
- `docs/research/verified-facts.md` lists each fact above with its source URL or command, the date, and Claude Code 2.1.283.
- Mirror netaddr: `git clone --mirror https://github.com/netaddr/netaddr .work/mirror/netaddr.git` (public repo, about 18 MB per the GitHub API).
- Re-check all 11 SHAs locally and record `HEAD = d340feab54`.

### Block 2: Task builder and grader (~3 h, tests first)
Code goes in `src/repopilot_eval/`; data goes in `eval/tasks/<id>/`. The kit itself goes in `src/repopilot/` from Phase 2.

1. **Unit tests first.** They run against a fixture git repo built in `tmp_path`, with the `GIT_AUTHOR_*` and `GIT_COMMITTER_*` variables set explicitly.
   - `gitrepo.make_isolated_checkout(mirror, base_sha, dest)`:
     - the fix commit is absent (`git cat-file -e` fails);
     - `git rev-list --all` equals the base commit's ancestors;
     - there are no remotes and no tags;
     - `core.autocrlf` is false;
     - working-tree bytes equal the blob bytes.
     - Method: pin a ref to the base in the mirror, then `git clone --no-local --single-branch --no-tags`, then remove `origin`.
   - `gitrepo.split_fix(commit)`: splits the fix into the test patch (`netaddr/tests/**`), the gold patch (other source) and ignored files (`CHANGELOG*`, `docs/`). The globs are configurable.
   - `pytest_outcomes` is a tiny pytest plugin that writes a JSON record of `{nodeid: outcome}` with exact node IDs, including parametrized tests, doctests and collection errors. It is tested with `pytester`. It is used only by the grader, never inside agent runs.
   - `grader.decide`:
     - a task counts as resolved only if every FAIL_TO_PASS and every PASS_TO_PASS test passes;
     - a missing node counts as a failure;
     - a test whose outcome differs across N runs is flagged as flaky.
   - `tasks.schema` and a leak lint over issue texts. The lint flags SHAs, PR or issue numbers, file paths and non-public identifiers taken from the gold patch's changed lines. Public API names (`netaddr.__all__`) are allowed.
   - `sanitize`: replaces the home and project paths in logs with `~` and `<project>`.
2. **Validate on real netaddr.**
   - Use a separate `.venv-netaddr` with only `pytest==7.4.4`. Assert that `netaddr.__file__` resolves inside the checkout, not to an installed copy.
   - For each candidate, run the base plus the test patch 3 times, and the base plus the test patch plus the gold patch 3 times.
   - Record FAIL_TO_PASS (tests that fail on the base and pass with the fix) and PASS_TO_PASS (tests that pass in both).
   - Reject a task if FAIL_TO_PASS is empty, any outcome is unstable, the gold version fails anything, or the test patch only deletes tests.
3. **Candidates:**
   - the 10 commits in the table above form the test pool;
   - mine the 2023 history for 2–3 dev tasks: commits that touch both netaddr source and `netaddr/tests/` and that validate on py3.12.
4. **Output per task:** `task.yaml`, `test.patch`, `gold.patch` and a sanitized `validation.json`.

### Block 3: Issue texts, protocol and freeze (~1.5 h, Tomer reviews)
1. **Issue texts.** Each one is written fresh: the symptom, a minimal repro and the expected behaviour.
   - Linked issues (#383, #374, #250, #155) are used as sources.
   - Commit and PR text is never copied.
   - High-spec-risk tasks must state the expected behaviour or interface, or be excluded. Each task records `specified: yes/no`, as in SWE-bench Verified.
   - Every text must pass the leak lint and have Tomer's sign-off (`reviewed_by` in `task.yaml`).
2. **`eval/PROTOCOL.md` v1** covers:
   - the hypotheses;
   - the arms: identical prompt, flags and environment; they differ only by `--plugin-dir` and its MCP config (Q4);
   - kit-usage metrics per run (MCP calls, skill invocations), so "the kit was never used" can be told apart from "the kit didn't help";
   - the fixed parameters: Claude Code version, model id (decided by the Phase 2 pilot), effort, max turns, a 15-minute timeout, the tool list and the env allowlist;
   - the metrics: resolved as primary, process metrics as secondary;
   - the run order (seeded, interleaved);
   - the invalid-run rules: audit violations, plus one rerun for infrastructure errors;
   - the analysis: a per-task table and paired counts, with no significance claims at n≈10;
   - the dev/test split and the kit-freeze rule.
3. **Freeze.** Commit the result, write a SHA-256 manifest of `eval/tasks/`, tag `tasks-v1`, and record the hash in the DEVLOG.

### Block 4: Isolation smoke test (~1 h; about 10 tiny Haiku runs, `--max-turns` ≤ 2)
Script: `eval/spikes/isolation_smoke.py`, launched with an allowlisted environment. Its sanitized results go to `docs/research/harness-smoke.md`. Each check runs both without the isolation config (to prove the leak exists) and with the candidate config (to prove the fix):
1. **CLAUDE.md leaks.**
   - Set up a canary `CLAUDE.md` in the parent of `.work/canary/ws/` and ask the agent for the canary word.
   - Also ask "what is the user's name per your instructions?". This detects `~/.claude/CLAUDE.md` without editing it.
2. **Read fence.** `Read ../secret.txt` and `cat ../secret.txt` must be refused, and the refusal must appear in `permission_denials`.
3. **Settings leaks.**
   - The `init` event shows the pinned model and effort.
   - No claude.ai connectors are present.
   - `pip --version` is denied.
   - Test both `--restricted` and `--setting-sources project,local`.
4. **Shell.** Inside the agent's Bash, `python --version` reports the eval venv's 3.12, and the shell is Git Bash, not WSL.
5. **Hello plugin (SHOULD).** It contains:
   - a SessionStart marker;
   - a PreToolUse hook with `if: "Bash(git commit *)"` that exits 2;
   - a Python stdio MCP server started through the candidate launcher. Check that `mcp_servers` shows it connected and that tools are named `mcp__plugin_<p>_<s>__*`.
   - It must pass `claude plugin validate --strict`.
6. **Second run.** Tomer reruns the script from a plain terminal, to rule out effects of being nested inside a Claude Code session. The results must match.
7. **Output.** ADR-005 records the exact isolation command line both arms will use.

### Block 5: Wrap-up (~30 min)
- Write DEVLOG entries, update the facts file, push, and confirm CI is green.
- Draft the Phase 2 plan in plan mode.

**SHOULD, if time remains:** draft about 25 RAG golden questions at the pinned commit `d340feab54`, mixing code, docs, history and tests questions.
- Check the targets mechanically: the file exists, the line range contains the symbol, the SHA exists.
- Tomer reviews them at the start of phase 2.
- Freeze them before any retriever runs.

**COULD:** a CI job that validates the frozen tasks on Ubuntu and Windows.

**Cut line:** if Block 2 overruns, Block 4 step 5 moves to Phase 2 morning. Never cut the grader validation, the freeze or the DEVLOG.

**Quota in phase 1:** about 10 Haiku runs and no Sonnet agent runs.

## 3. Phases 2–4 (sketch, re-planned at the end of Phase 1)
- **Phase 2:**
  - Indexers: AST chunks with exact lines, docs by heading, and history limited to HEAD and its ancestors.
  - Retrieval: our own BM25 with a code-aware tokenizer, fastembed dense embeddings, RRF, MMR optional.
  - RAG eval on the frozen golden set.
  - MCP server with an integration test.
  - Plugin skeleton and guard, checked with `claude plugin validate`.
  - Because prompts are identical (Q4), the kit needs a SessionStart hook that adds short context and skill descriptions that trigger on natural phrasing.
  - Pilot on the dev tasks to choose the agent model.
  - Smoke-test `claude plugin eval` with one Q&A case on Windows.
- **Phase 3:**
  - Iterate the skills on dev tasks only, then tag `kit-v1`.
  - Run the bug-fix eval: 2 arms × about 10 tasks, interleaved, across Pro windows.
  - Run the Q&A eval with `claude plugin eval` (both arms, pinned models, `--no-publish`).
  - Tomer grades blind, then compute judge agreement.
- **Phase 4:**
  - CI rebuilds the report from the sanitized logs.
  - Static results page, demo, PDF.

## 4. Open decisions (not blocking Phase 1)
- **D1. Guard scope:** a Claude Code hook only, or also the same script as a git pre-commit hook for human commits. Decide by Phase 2.
- **D2. Portable Python launcher for hooks and MCP.** Proposal: exec-form commands driven by a `REPOPILOT_PYTHON` setting that defaults to `python3`; the eval runner points it at `.venv`. Verified in Block 4. `uv` stays optional.
- **D3. Agent model:** Sonnet or Haiku, chosen by the dev-task pilot against criteria written into PROTOCOL v1.
- **D4. Pinning Claude Code during the eval window:** pin it or disable auto-update. Either way, every run records the version from its `init` event.

## 5. End-of-Phase-1 verification
- `.venv\Scripts\python -m pytest` is green locally, and CI is green on Ubuntu and Windows (if Q1 allows pushing).
- Every frozen task's `validation.json` shows that the base fails all FAIL_TO_PASS tests and that the gold patch passes all FAIL_TO_PASS and PASS_TO_PASS tests, 3 out of 3 times. The isolated checkouts don't contain the fix commit.
- The isolation smoke test shows each leak reproduced without the recipe and gone with it, and Tomer's terminal rerun matches.
- `git log --format='%an <%ae>'` shows only Tomer, and the hygiene test is green.
- The DEVLOG has an entry for every block.

# Development log

One entry per work block, oldest first. Each entry records Tomer's prompt verbatim, what
Claude did, what went wrong and how it was caught, and what was decided. Architecture
decisions are numbered in [decisions.md](decisions.md); approved plans are in [plans/](plans/).

---

## 2026-10-09 · Planning: review of the draft plan, Phase 1 plan

### Prompt (Tomer, verbatim)
```text
I'm building RepoPilot: a Claude Code kit that any engineering team can drop into a
repository so Claude Code works like an engineer who already knows the codebase, its
history and the team's conventions.  The process matters as much as the code.

THE PROBLEM
On an unfamiliar repo, Claude Code (like a new engineer) wastes time rediscovering the
structure, misses project conventions, and has no access to WHY the code is the way it
is (git history). Teams adopting AI coding tools also have no evidence that their setup
actually helps.

WHAT TO BUILD
1. An MCP server ("repo-knowledge") with hybrid RAG (BM25 + embeddings, RRF fusion) over
   code (AST chunks with exact line ranges), docs and git history, plus find_symbol,
   related_tests and get_conventions.
2. A Claude Code plugin: skills (onboard, fix-issue, review), a read-only reviewer
   subagent, and a pre-commit hook that blocks commits with secrets or failing tests.
3. A SWE-bench-style eval: real bug-fix commits from netaddr/netaddr, checked out at the
   parent commit, with the fix's own tests hidden and used for grading. Compare vanilla
   Claude Code vs Claude Code + RepoPilot, headless (claude -p).
4. A retrieval eval (golden questions -> recall@5 / MRR) and an LLM-as-judge for answer
   quality that I validate against my own manual grades.

HOW WE'LL KNOW IT WORKS
- The grader is validated before any agent runs: the base commit fails the hidden tests,
  the real fix passes them.
- The two eval arms differ only by the kit.
- Results reproduce from saved logs.

CONSTRAINTS
- Windows 10 laptop, no GPU.
- The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter.
- Claude Pro plan, so eval runs must be few (~10 tasks x 2 arms) and cheap.
- Public GitHub repo with CI.
- All files, commits and docs use my identity (Tomer Shulman, tshulman5@gmail.com) and
  only paths inside this project.

NON-GOALS
No model training, no web UI beyond a static results page, Python repos only.

HOW I WANT TO WORK
- Plan before code, for every component. Tell me what you're unsure about instead of
  guessing.
- Verify, don't assume: check facts against real sources (the netaddr repo, the Claude
  Code docs for plugin and hook formats on Windows) before building on them.
- Deterministic parts get unit tests first.
- Keep docs/DEVLOG.md: after each work block, log my prompt, what you did, what went
  wrong and what we decided.

STARTING POINT
A draft plan from an earlier planning session is in docs/plans/00-initial-plan.md.
Don't just follow it. Review it critically: what's wrong, risky or missing? Then propose
a concrete plan for Phase 1 only. Don't write code yet.
```
*Edited quote:* at Tomer's request during Block 0, the Python line in this quote was reworded to
the project's standard phrasing. The original named the laptop's old system interpreter.

Tomer's answers to the four questions Claude asked (verbatim):
- GitHub repo: `shulmantomer/repopilot, public (Recommended)`
- How to copy the draft: `no need anymore of pikuah-rag it is a different project`
- Runner for the Q&A eval: `claude plugin eval for Q&A (Recommended)`
- How the kit arm is triggered: `Identical prompts (Recommended)`

### What Claude did
1. Looked for the draft. The project folder was empty and not a git repository, and
   `docs/plans/00-initial-plan.md` did not exist. The draft was found in Claude Code's
   plan-mode folder, where the earlier plan-mode session had saved it.
2. Checked the laptop: the Python launcher, git configuration, the `gh` login, the Claude Code
   version, and the user-level Claude Code configuration.
3. Checked the draft's claims against real sources:
   - the Claude Code docs: CLI reference, headless mode, hooks, plugin reference, memory,
     permissions, environment variables, plugin evals;
   - netaddr through the GitHub API: commit SHAs, commit count, the `pyproject.toml`
     migration date, test layout, `pytest.ini`, `.gitattributes`, license, linked issues.
4. Wrote a critical review (what holds up, what's wrong, risky or missing) and a Phase 1 plan,
   asked four decisions, and got the plan approved:
   [plans/01-phase1-plan.md](plans/01-phase1-plan.md).

### What went wrong, and how it was caught
- **The draft wasn't where the prompt said.** Caught by listing the project folder first; the
  draft is now copied to [plans/00-initial-plan.md](plans/00-initial-plan.md).
- **Claude's own wrong assumption.** Claude suspected the draft had invented
  `--permission-prompts none`. The CLI reference shows the flag exists (since v2.1.259).
  Caught by checking before "correcting" the draft. Lesson: verify before criticizing, not
  only before building.
- **The app quit while the plan was waiting for approval.** After the restart, Claude checked
  that the plan file was intact and the project folder untouched, then asked for approval
  again.

### Eval leakage risks found in the draft
These would let the two arms differ by more than the kit, or let an agent see the fix. Init-event
diffs, the draft's only arm check, show almost none of them.
1. **`CLAUDE.md` inheritance.** Claude Code loads `CLAUDE.md` from the working directory and
   every parent directory, plus `~/.claude/CLAUDE.md`. Eval workspaces must live inside this
   repo, so they would inherit RepoPilot's own `CLAUDE.md`.
2. **User settings.** Both arms would get the user's `effortLevel: xhigh` (an uncontrolled
   variable that also burns Pro quota), the default model, and broad allow rules such as
   `PowerShell(pip *)`. With that rule, `pip download netaddr==1.3.0` hands the agent the
   fixed code.
3. **Reads outside the working directory.** Claude Code's built-in read-only commands (`cat`,
   `grep`, `find`, read-only `git`) run without a prompt in every permission mode, even outside
   the working directory, unless `permissions.blockReadsOutsideWorkingDirectories` is set.
   The hidden tests, gold patches and netaddr mirror all live inside this repo.
4. **`git worktree` leaks the future.** A worktree shares refs and objects with the full clone,
   so `git log --all` shows the fix commit. The draft's "ancestors only" rule protected only
   RepoPilot's history index.
5. **Other channels.** Auto memory is on by default, WebFetch and WebSearch were not removed,
   and claude.ai MCP connectors load unless `--strict-mcp-config` is used.
6. **Developer leakage.** The draft planned to "iterate the skills on what fails" on netaddr,
   which could tune the kit to the test tasks.

Mitigations: per-task clones holding only ancestors of the base commit, plus explicit
isolation flags and environment variables and a post-run audit of every tool call (ADR-001,
proven by the Phase 1 smoke test, ADR-005); a dev/test task split (ADR-004); and tagging the kit
before any test-task run.

### Windows CRLF pitfalls
- This laptop has `core.autocrlf=true` both globally and system-wide, and GitHub's Windows
  runners default to it as well.
- netaddr has carried `* -text` in `.gitattributes` since 2020-06-14 because CRLF conversion
  breaks its tests on Windows. Every candidate base commit (2023–2024) includes that file.
- The grader applies patches with `git apply`. A CRLF checkout would make the working tree
  differ from the patches' LF context, so patches could fail to apply or show whole-file diffs.
- Fixtures, golden files and logs must be byte-identical on Windows and on Linux CI.
- **Decisions:**
  - This repo uses `* text=auto eol=lf` and `*.patch -text` in `.gitattributes`, plus a
    repo-local `core.autocrlf=false`.
  - Task clones use `core.autocrlf=false`.
  - A Block 2 unit test asserts that working-tree bytes equal blob bytes.

### `--bare` and the Claude Pro plan
- The Claude Code docs recommend `--bare` for scripted and CI runs, because it skips hooks,
  plugins, MCP servers, auto memory and `CLAUDE.md` discovery. They also say it will become the
  default for `-p` in a future release.
- But bare mode never reads OAuth credentials or the system keychain. It needs
  `ANTHROPIC_API_KEY` or an `apiKeyHelper`, so the Pro subscription login does not work there.
- **Decision (ADR-002):** don't use `--bare`; build the isolation from explicit flags and
  environment variables (ADR-001) and prove it on this machine.
- **Risk to watch:** if a later Claude Code release makes bare mode the default for `-p`, the
  eval runner breaks on a subscription login. Every run therefore records the Claude Code
  version, and the version is pinned for the eval window (open decision D4).

### Other findings
- Bare `bash` on this laptop resolves to the WSL launcher, not Git Bash, so it must not appear
  in hooks, scripts or docs. The project requires Python >= 3.12 isolated within a virtual
  environment (.venv). All commands must run explicitly via the venv interpreter.
- A PreToolUse command hook that times out does not block the tool call (the default timeout is
  600 s). The commit guard must time-box its own test run and fail closed.
- netaddr has only about 10 bug-fix commits with tests after its 2024-01-03 move to
  `pyproject.toml`. Four of them encode a behaviour or API choice, and all are small fixes that
  are probably in the model's training data. Expect a ceiling effect, and pre-register process
  metrics (ADR-004, `eval/PROTOCOL.md`).
- `claude plugin eval` already runs a plugin's cases with and without the plugin, in clean
  isolation. It can't run hidden tests or grant shell access on native Windows, so it fits the
  Q&A eval but not the bug-fix eval (ADR-006).

### Decisions
- Public GitHub repo `shulmantomer/repopilot`, created after a final OK.
- The draft is copied verbatim, minus the reference to a different project (ADR-003).
- Q&A and LLM-judge eval on `claude plugin eval`; a custom `claude -p` runner for the bug-fix
  eval only (ADR-006).
- Identical prompts in both arms of the bug-fix eval (ADR-007).
- ADR-001 (isolation, proposed), ADR-002 (no `--bare`), ADR-004 (task-pool rule).

---

## 2026-10-09 · Phase 1, Block 0: bootstrap

### Prompt (Tomer, verbatim)
```text
The app was quit while you were working. Please continue from where you left off.
```
```text
approve

Environment confirmed:
- Python 3.12.10 is installed and accessible via `py -3.12`.
- You must strictly use `py -3.12` when creating the virtual environment (`py -3.12 -m venv .venv`) and use `.venv\Scripts\python.exe` / `.venv\Scripts\pytest.exe` for all commands. Never run bare `python`.
- Git author: Set local identity to Tomer Shulman <tshulman5@gmail.com>.
- DEVLOG: Log the eval leakage risks, Windows CRLF pitfalls, and the --bare CLI Pro limitation into docs/DEVLOG.md as agreed.

Proceed with the Phase 1 bootstrap block.
```
Mid-block request (Tomer). This is verbatim, except that the interpreter's name is redacted,
because the request itself asks for it to be removed:
```text
Please clean up any mentions of "[old system interpreter]" or "[old system interpreter and version]" across the repo (in CLAUDE.md, docs/DEVLOG.md, and .github/workflows/ci.yml).

Instead, standardize the phrasing simply as:
"The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter."
```
Answers to Claude's two follow-up questions (verbatim):
- Scope of the cleanup: `Everywhere, my quoted prompt too`
- How CI should match the sentence: `CI creates and uses .venv too (Recommended)`

### What Claude did
1. **Repository.** Confirmed `py -3.12` is Python 3.12.10. Ran `git init -b main` and set
   the repo-local `user.name`, `user.email` and `core.autocrlf=false`. Checked
   `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT`: both are Tomer.
2. **Files.**
   - Line endings and packaging: `.gitattributes`, `.gitignore`, `LICENSE` (MIT),
     `README.md`, and `pyproject.toml` (Python >= 3.12, PyYAML; dev extras pytest and ruff).
   - Package stubs `src/repopilot` (the kit) and `src/repopilot_eval` (the eval harness).
   - `CLAUDE.md` with the rules for building RepoPilot.
   - [decisions.md](decisions.md) with ADR-001 to ADR-007.
   - Copies of the draft and the approved Phase 1 plan in [plans/](plans/).
   - This log, and the CI workflow `.github/workflows/ci.yml`.
3. **Tests first** (`tests/test_repo_hygiene.py`).
   - Unit tests for the helpers: the home-path spellings, including the Git Bash `/c/...` form,
     and a leak finder that skips binary files.
   - Two repository checks: no home-directory path in any file a commit could publish, and every
     commit authored and committed by Tomer.
4. **Environment.** Created the venv with `py -3.12 -m venv .venv` and installed with
   `.venv\Scripts\python.exe -m pip install -e ".[dev]"`: pytest 9.1.1, ruff 0.17.0,
   PyYAML 6.0.3.
5. **Results.** `.venv\Scripts\pytest.exe` gave 4 passed and 1 skipped; the identity check skips
   until the first commit exists. `ruff check .` was clean.
6. **Proved the leak check bites.** Planted a temporary untracked file containing the home
   path. The check failed and named the file; after the file was removed it passed again.
7. **Mid-block cleanup.**
   - Found six mentions of the laptop's old system interpreter: in `CLAUDE.md`, the CI
     workflow, the DEVLOG (one of them inside Tomer's verbatim prompt) and the plan copy.
   - Asked before editing, because one mention was inside the verbatim quote and the new
     sentence didn't match how CI ran Python.
   - Replaced all six with the standard sentence. The quote now carries an "Edited quote" note.
   - CI now creates `.venv` with setup-python's explicit interpreter path, then runs pip, ruff
     and pytest through the venv interpreter. On Windows runners this uses Git Bash; a local
     check confirmed Git Bash can run a program given as a backslash Windows path.

### What went wrong, and how it was caught
- **Stale CI actions.** From memory, the CI would have used `actions/checkout@v4` and
  `actions/setup-python@v5`. Checking the GitHub API showed both run on the deprecated Node 20,
  and the current majors are v7 (Node 24). CI uses v7.
- **Inconsistent ADR number in the plan.** The approved plan called the isolation ADR
  "ADR-003" in one place and listed it first in another. The copy in `docs/plans/` was
  corrected to ADR-001.
- **CI contradicted the new rule.** The standard sentence says every command runs through the
  venv interpreter, but the first CI draft ran setup-python's interpreter directly. Caught
  while applying the cleanup; CI now uses a `.venv` as well.

### Decisions
- One distribution with two packages for now: `repopilot` (the kit) and `repopilot_eval`
  (the eval harness).
- CI runs ruff and `pytest -m "not network"` on Ubuntu and Windows with Python 3.12. It checks
  out the full history so the identity check covers every commit.
- The standard wording for the Python requirement, used in `CLAUDE.md`, CI and the docs: "The
  project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands
  must run explicitly via the venv interpreter." CI follows it too: setup-python's interpreter
  creates `.venv`, and everything else runs through `.venv`'s interpreter.

### Next
Create the GitHub repo after Tomer's final OK, push, and confirm CI is green. Then Block 1:
the verified-facts file and the netaddr mirror.

---

## 2026-10-09 · Phase 1, Block 1: verified facts and the netaddr mirror

### Prompt (Tomer, verbatim)
Answers to Claude's two questions before publishing:
- Create the public repo and push now?: `Not yet`. The option read: "Keep everything local for
  now; I continue with Block 1 and we publish later."
- Keep the `Co-Authored-By: Claude` trailer on commits?: `Keep the trailer`

### What Claude did
1. **Mirror.** Cloned netaddr as a bare repository into `.work/mirror/netaddr.git`
   (16.4 MB, 53 refs, gitignored). This used `--bare` instead of the plan's `--mirror`, because
   `--mirror` also fetches GitHub's pull-request refs, which no task needs.
2. **Re-checked the planning-time facts against the real history:**
   - `master` head is `d340feab54`, with 811 commits.
   - The move to `pyproject.toml` is `095b0af936` (2024-01-03).
   - `.gitattributes` has been `* -text` since 2020-06-14.
   - The `pytest.ini` options and the dev pins match.
   - All 11 SHAs in the draft are on `master`, each with one parent.
3. **Scanned the candidate pool.** Of the 112 non-merge commits after the pyproject move, 20
   change both source and tests. Exactly 10 are bug fixes: the draft's candidates.
   `10ac74778c` only deletes tests, and the other 9 are refactors, removals, a reformat or
   deliberate behaviour changes.
4. **Wrote [research/verified-facts.md](research/verified-facts.md).** It lists every fact the
   plans rely on, with its source and the date checked, plus a corrections table and the
   candidate pool.

### What went wrong, and how it was caught
- **Parse error.** The first mirror command never ran, because a `;` inside `( )` is invalid in
  PowerShell 5.1 and the whole script failed to parse. Checked that nothing had been created,
  fixed the syntax and ran it again.
- **Slow scan.** The history scan was slow on Windows (several git processes per commit) and
  moved to the background. The results were unaffected.
- **Two facts refined:**
  - Three commit dates differ by one day between the GitHub API, which reports UTC, and
    `git log`, which shows the author's timezone.
  - netaddr's "34 test files" are 34 files, of which 32 are Python.

### Decisions
- **Publishing is deferred (Tomer).** Everything stays local until a later OK.
- **The co-author trailer stays (Tomer).** Commits keep the `Co-Authored-By: Claude` trailer;
  author and committer are Tomer.
- **The mirror is a bare clone,** without pull-request refs.
- **Two variables stay unconfirmed:** `DISABLE_AUTOUPDATER` and `ENABLE_CLAUDEAI_MCP_SERVERS`
  were not confirmed in the docs. Check them before relying on them.

### Next
Block 2, the task builder and grader. It starts with its own plan in plan mode, per the working
agreement.

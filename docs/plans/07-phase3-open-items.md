# Closing Phase 3: the plugin's own MCP route, and the `claude plugin eval` smoke test

## Context
- **Where we are.** The 18 test runs are done and committed (`0d3203f`).
- **What Tomer decided:**
  - the write-up sticks to what the data shows;
  - no `kit-v2` now;
  - the two open Phase 3 items are finished first, after a short plan;
  - then Phase 4 is planned.
- **The two items:**
  1. **The plugin's own `.mcp.json` route** (the product route). The eval always started the
     server through `--mcp-config` under `--strict-mcp-config`. The route a user gets has never
     run in a session (harness-smoke.md, "Limits").
  2. **The `claude plugin eval` Q&A smoke test** (ADR-006: "Still needs a smoke check on native
     Windows").
- **Found while planning** (docs, read 2026-10-11, and this laptop; no agent run):
  - **Each eval run starts in an empty workspace.** Files or a git repository come only from a
    case's Bash `scaffold_script`, run with `--scaffold`.
  - **Runs get an allowlisted environment:** PATH, provider and `ANTHROPIC_*`/`CLAUDE_CODE_*`
    settings, and `EVAL_*`. **`REPOPILOT_PYTHON` doesn't reach a run,** so the plugin's server
    and both hooks fall back to `python3`.
  - **On this laptop, `python3` is only the Microsoft Store alias.** There's no `python3.exe` in
    the Python 3.12 install and no Store Python, so the fallback can't start the server or the
    hooks.
  - **A venv launcher renamed to `python3.exe` probably won't work either:** the redirector looks
    for its own file name in the base install.
  - **Cases must live below the plugin folder** (`evals/`). Adding them to `plugin/` would move
    the plugin's tree away from `kit-v1`'s.
  - **Real MCP servers need `--mocks off`,** and their tools a grant:
    `--allow-tools "mcp__plugin_repopilot_repo-knowledge__*"`.
  - **Non-interactive runs need `--trust-plugin`.**
  - **The server picks its repository** from `--root`, else `CLAUDE_PROJECT_DIR`, else the
    current folder. Under a new route, a wrong cwd would silently index the wrong repository.

## What stays fixed
- **`plugin/`, `src/repopilot/`** (the `kit-v1` trees) and **`eval/tasks/`** (frozen) don't
  change.
- **Only the harness changes** (`src/repopilot_eval/`), with tests, plus new case files.
- **The `python3` fallback on Windows is recorded** as a known limitation, and its fix goes to
  Future Work (no `kit-v2` now).

## Step 1: the product route (kit smoke over the plugin's `.mcp.json`)
**What it reuses:** `kitsmoke.py`. One session already exercises:
- the 4 tools, the skills listed and the reviewer agent;
- the session-context hook;
- the commit guard against a planted fake key.

**Changes (tests first):**
- **`claude_cli.RunOptions`** gets `strict_mcp: bool = True`. `build_command` leaves out
  `--strict-mcp-config` when it's false.
- **`kitsmoke` gets a route:**
  - `"mcp-config"`: today's route, the default;
  - `"plugin"`: no `--mcp-config` and no `--strict-mcp-config`. The server comes from
    `plugin/.mcp.json`, and its index is built in memory at startup.
- **What the route sets:**
  - the server name it expects: `repo-knowledge` or `plugin:repopilot:repo-knowledge`;
  - the tool prefix: `mcp__repo-knowledge__` or `mcp__plugin_repopilot_repo-knowledge__`;
  - the settings' allow rule;
  - the prompt's tool names.
- **The plugin route's environment** is the recipe's, so `REPOPILOT_PYTHON` is set, as the
  product requires, plus `REPOPILOT_MCP_LOG` for the server's request log.
- **A new check, `server_root`:** the `search` answer cites `netaddr/` paths, not RepoPilot's own
  files. The server log doesn't record its root, so this is how a wrong cwd gets caught.
- **The other MCP servers** listed in the init event are recorded by name: without
  `--strict-mcp-config`, user-level servers could load.
- **CLI:** `kit-smoke --route plugin [--dry-run | --allow-agent-runs]`.

**Run:**
- the dry run, then **1 session** (Haiku 5.5, as before);
- results go to `eval/kitsmoke/results/`, sanitized, and the report names the route.

**Without `REPOPILOT_PYTHON`:**
- not run as a session: the fallback would launch the Store alias, which can open the Store on
  the screen;
- recorded from the facts above instead.

## Step 2: the Q&A smoke test on `claude plugin eval`
**The case** (committed at `eval/qa/cases/g10-is-global/`), from golden question g10 at the
golden set's commit `d340feab54`:
- **`prompt.md`:**
  - frontmatter: `runs: 1`, `max_turns: 20`, `timeout_seconds: 300`,
    `allowed_tools: [Read, Glob, Grep, Skill]`;
  - body: g10's question, asking for the file and function.
- **`case.yaml`:** `schema_version: "1.1"`, `name`, and `context.scaffold_script: scaffold.sh`.
- **`scaffold.sh`:** a template with `@MIRROR@` and `@COMMIT@`.
  - It clones the local mirror's `master` into the empty workspace, with
    `core.autocrlf=false`.
  - It checks out the commit and removes the remote.
  - The committed file has no absolute paths.
- **Graders:**
  - `regex`: the reply names `netaddr/ip/__init__.py`;
  - `llm`: a PASS/FAIL rubric on `IPAddress.is_global`. It's written from the source at
    `d340feab54`, after reading it;
  - `tool_used`: `mcp__plugin_repopilot_repo-knowledge__search`, marked `arm: with-only` (a
    plugin-fired indicator, not scored).

**The harness** (`repopilot_eval/qasmoke.py`, tests first), with CLI
`qa-smoke [--dry-run | --allow-agent-runs]`:
- **Stage, under `.work/qa-smoke/<run-id>/`:**
  - copy `plugin/` and put the case under the copy's `evals/`, filling in the scaffold template;
  - **the copy's one deviation:** its `.mcp.json` and `hooks.json` name the main `.venv`'s
    Python directly, instead of `${REPOPILOT_PYTHON:-python3}`, which a run can't receive. The
    server also gets `--log` for its request log.
  - **Checks:** every other file is byte-identical to `plugin/`, and the deviation is listed in
    the record.
- **The environment:**
  - the existing allowlist (`agentenv.agent_environment`);
  - PATH: Git's `bin` (Git Bash) first, so `bash` can't resolve to WSL's launcher, then
    Git's `cmd`, then the system folders;
  - `DISABLE_UPDATES=1`, `DISABLE_AUTOUPDATER=1` and `CLAUDE_CODE_GIT_BASH_PATH`.
- **The command:**

  ```text
  claude plugin eval <copy> --runs 1 --model claude-haiku-5-5 --judge-model claude-haiku-5-5
    --mocks off --allow-tools "mcp__plugin_repopilot_repo-knowledge__*" --scaffold
    --trust-plugin --no-publish --threshold 0 --max-cost-usd 5 --output-dir <.work/...>
  ```

  - `--threshold 0`: exit 0 means it ran.
  - `--max-cost-usd 5` is only a backstop: 2.1.283's estimate for Haiku 5.5 runs about 35 times
    too high.
- **Gates before any model call:**
  - `claude --version` prints 2.1.283;
  - `claude plugin validate --strict` passes on the copy;
  - the scaffold runs under Git Bash in a scratch folder, and the checkout lands at
    `d340feab54`;
  - the dry run prints the command and the environment's variable names.
- **After the run:**
  - `claude --version` again;
  - a summary from `aggregate-result.json` and the server log:
    - per arm: the score, each grader's verdict, the run error and the turns;
    - the kit tool calls, and `server_root`;
    - `claudeVersion` and `costUsd` (Claude Code's estimate; recorded, not used);
  - **saved, sanitized:** to `eval/qa/smoke/results/<run-id>.json` and `.md`. `report.html` and
    the raw files stay in `.work`.

## Agent runs this plan asks Tomer to approve
| What | Expected | At most |
|---|---|---|
| Step 1, the product route | 1 session | 2 (one rerun after a harness fix) |
| Step 2, the plugin eval smoke test | 2 sessions (with and without the plugin) + 3 judge votes per run = 6 short judge calls | 4 sessions + 12 judge calls (one rerun after a harness fix) |

- **Model:** Haiku 5.5 throughout.
- **Cheap failures:**
  - a case that doesn't load ends the command with exit 1;
  - the docs say the scaffold runs before Claude starts, and a failing scaffold scores the run
    0 with `scaffold failed`. So neither should reach the model.
- **No other runs.** No Sonnet runs and no test tasks.

## Records
- **This plan** goes to `docs/plans/07-phase3-open-items.md`. Tomer's prompt and answers are
  already in the DEVLOG.
- **ADR-006:** a dated status note with the smoke-test result. ADR-019 only if a decision
  follows. For example: the full Q&A eval moves to Future Work, because kit-v1 can't receive
  its Python under `plugin eval`.
- **`verified-facts.md`:**
  - the plugin route's server name and status;
  - its root resolution;
  - how the scaffold ran on native Windows;
  - plugin eval's environment and the Python lookup;
  - the results' schema as observed.
- **DEVLOG entry, then a commit** (Tomer's identity, no remote).
- **Then** plan mode for Phase 4.

## What I'm unsure about
- **Which bash runs a scaffold on native Windows.** Git Bash comes first on PATH. If it fails
  anyway, the run scores 0 before the agent starts, and I fix it, within the rerun budget.
- **Whether 2.1.283's `plugin eval` matches today's docs** (case schema 1.1, field names). Its
  `--help` matches. A case that doesn't load stops before any run.
- **The plugin-route server's cwd and `CLAUDE_PROJECT_DIR`.** `server_root` catches a wrong
  repository.
- **An unrecognized judge model.** `claude-haiku-5-5` is pinned as the judge. If the judge
  path rejects it, the rerun uses `--judge-model haiku`, and that's recorded.
- **Side effects of `--trust-plugin`:** whether it records trust in Claude Code's config. To be
  checked and recorded.
- **Server tools when a plugin route loads.** Without `--strict-mcp-config`, Tomer's user-level
  MCP servers may load too. Their names are recorded.

## Verification
- **Checks:** pytest (`-m "not network"`) is green, ruff and the format check are clean, and the
  hygiene tests pass on the new case files and results.
- **Unit tests:**
  - the command with and without `--strict-mcp-config`;
  - the route's names, allow rule and prompt;
  - `evaluate` on synthetic plugin-route transcripts, including a wrong-root case;
  - the copy's byte equality and its listed deviation;
  - filling the scaffold template;
  - the eval environment: PATH order, `DISABLE_UPDATES`, nothing outside the allowlist;
  - the exact eval command;
  - the summary from a minimal synthetic `aggregate-result.json`.
- **Step 1 passes when:**
  - every kit check passes over the plugin route: `server_connected` as
    `plugin:repopilot:repo-knowledge`, the 4 tools, the session context and the commit guard;
  - `server_root` is ok.
- **Step 2:**
  - the run either produces a graded with-arm and without-arm, with real `repo-knowledge` calls
    in the server log, or stops with a recorded cause;
  - both outcomes answer ADR-006's open question, and the result is reported as found.

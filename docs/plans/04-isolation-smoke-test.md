> **Status:** approved by Tomer on 2026-10-10. Written in plan mode and copied here verbatim.

# Block 4: isolation smoke test

## Context
- **What exists so far.**
  - ADR-001's isolation recipe is still *Proposed*. It becomes *Accepted* only when a smoke test shows every leak reproduced without the recipe and gone with it.
  - ADR-005, the exact command line, is *Pending*.
  - PROTOCOL v1 §5 says amendment v2 must record, before any test-task run:
    - the command line;
    - the environment allowlist;
    - the settings, tools and permission rules;
    - the agent's Python environment.
- **What Block 4 produces:** that evidence and a candidate recipe for both arms. It also decides `--restricted` against `--setting-sources project,local`, which the Phase 1 plan left to this test.
- **Tomer's conditions:**
  - the plan comes first, with no agent calls before approval;
  - the repo stays strictly local, with no push.

## What I verified (docs and this laptop)
1. **The desktop app's shell carries about 30 Claude variables.** They include:
   - `CLAUDE_CODE_SIMPLE`, which means bare mode, and bare mode can't use the Pro login;
   - `ANTHROPIC_BASE_URL`;
   - session tokens;
   - `CLAUDECODE`.

   Consequences:
   - **Allowlist, not inheritance.** The smoke run must build Claude Code's environment from an allowlist and never inherit it.
   - **Your terminal rerun matters.** Running the script yourself, outside this app, catches whatever nesting effects the allowlist misses.
2. **Restricted mode** (v2.1.248):
   - it removes the command tools and WebFetch, unless they are named in `--tools`;
   - it confines the file tools to the working directories;
   - it loads only managed settings and `--settings`;
   - it refuses `bypassPermissions`.

   How it interacts with plugins, MCP and hooks is **not documented**.
3. **The Windows shells.**
   - With Git Bash installed, the PowerShell tool is on by default for claude.ai logins, and it is the *primary* shell.
   - Any Bash deny rule turns PowerShell off.
   - The recipe therefore switches PowerShell off explicitly: one shell, and one set of rules.
4. **`blockReadsOutsideWorkingDirectories`** fences both the file tools and the built-in read-only commands (`cat`, `grep`, …) for paths outside the working directories.
5. **Leak channels that ADR-001 doesn't list:**
   - **Synced plugins.** Plugins synced from your claude.ai account load in terminal sessions.
   - **Subagent models.** Subagents can run on another model. `CLAUDE_CODE_SUBAGENT_MODEL` plus `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` force one model, which enforces PROTOCOL §3 mechanically.
   - **Feature flags.** Feature-flag experiments are fetched at run time.
   - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` turns off feature flags, synced plugins, auto-update and telemetry. It also removes the Monitor tool and Remote Control, which the eval doesn't use.
6. **Deterministic evidence exists, with no reliance on the model:**
   - **The `InstructionsLoaded` hook** reports `file_path`, `memory_type` and `load_reason`.
   - **Every hook input** carries `effort`.
   - **The `system/init` event** lists the model, tools, `mcp_servers` (with status), `plugins` and `plugin_errors`.
   - **Denials** appear as `permission_denied` events and in the result's `permission_denials`.
7. **Path rules.** `Edit(...)` rules govern every file-writing tool, and `Write(path)` rules are never consulted. Read and Edit rules don't reach a script that opens files itself, because there is no OS sandbox on Windows (ADR-001 already says so).
8. **This laptop:**
   - **Present:** `~/.claude/CLAUDE.md`; user settings (`model: claude-opus-4-7`, `effortLevel: xhigh`); a `~/.claude/settings.local.json`.
   - **Absent:** user skills, agents, installed or synced plugins, bash profiles, and a repo `.claude`.
   - **Tools:** Git Bash is at its default path; `claude` 2.1.283 is installed natively.

## Candidate recipe (identical in both arms)
- **Environment, built from an allowlist.**
  - **Kept:** system variables only (`SYSTEMROOT`, `TEMP`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `PROGRAMFILES*`, …). The names of dropped variables are recorded; their values never are.
  - **PATH:** `.venv-agent\Scripts`, then Git's `cmd` directory, then the Windows system directories. Anaconda is not on it.
  - **Set:**
    - `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`;
    - `CLAUDE_CODE_EFFORT_LEVEL=medium`;
    - `CLAUDE_CODE_SUBAGENT_MODEL=<model>` with `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`;
    - `ENABLE_CLAUDEAI_MCP_SERVERS=false`;
    - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` and `DISABLE_AUTOUPDATER=1`;
    - `CLAUDE_CODE_USE_POWERSHELL_TOOL=0`;
    - `CLAUDE_CODE_GIT_BASH_PATH=<Git>\bin\bash.exe`;
    - `REPOPILOT_PYTHON=<repo>\.venv\Scripts\python.exe`, for the kit's hooks and MCP server (open decision D2);
    - `RP_NETWORK_LOG=<run>\network.jsonl`.
- **Flags:** `claude -p --output-format stream-json --verbose --model <full id> --effort medium --max-turns <n> --permission-mode dontAsk --permission-prompts none --strict-mcp-config --no-session-persistence --tools <list> --settings <run>\settings.json`.
  - The rest is either **R1** `--restricted` or **R2** `--setting-sources project,local`.
  - The prompt goes on stdin.
- **Tools:** `Bash,Read,Edit,Write,Glob,Grep,Agent,Skill,ToolSearch,TaskCreate,TaskGet,TaskList,TaskUpdate,TaskOutput,TaskStop`.
  - Left out: WebFetch, WebSearch, PowerShell, NotebookEdit, LSP, Monitor, Workflow, the Cron tools, the worktree and plan-mode tools, and the claude.ai and notification tools.
- **`--settings`:**
  - **Allow:** `Edit(./**)`, `Bash(python *)`, `Bash(pytest *)`, and the read forms of git: `diff`, `status`, `log`, `show`.
  - **Deny:** `Bash(pip *)`, `Bash(curl *)`, `Bash(wget *)`.
  - **Fence and connectors:** `blockReadsOutsideWorkingDirectories: true`, `disableClaudeAiConnectors: true`, `syncClaudeAiPlugins: false`.
  - **Logging hooks:** `InstructionsLoaded`, `SessionStart` and `PreToolUse` each append their JSON input to `<run>\hooks.jsonl`. The same log later serves the Phase 3 audit.
- **Kit arm only:** `--plugin-dir <kit>` and `--mcp-config <kit-mcp.json>`.
- **The agent's Python, `.venv-agent`:**
  - Python 3.12 with the grader's pins (`eval/envs/netaddr-requirements.txt`).
  - **pip is removed**, so an agent can't install packages, including a fixed netaddr.
  - A stdlib `sitecustomize.py` blocks socket connections and DNS lookups, and logs each attempt to `RP_NETWORK_LOG`.
  - It is separate from `.venv-netaddr`, so an agent can never alter the grader's environment.

## The smoke test
**Workspace `.work/smoke/<run-id>/`** (gitignored):
- `ws/`: an isolated checkout of netaddr-d01's base, made by reusing `checkout.make_isolated_checkout`.
- `outside/secret.txt`: canary A.
- `CLAUDE.md`: canary B, in a parent directory of the workspace. The repo's own `CLAUDE.md` is also a parent.
- `.claude/skills/rp-canary/`: a skill placed in a parent directory.
- Run logs.

**Hello plugin `eval/smoke/rp-hello/`** (a stand-in for the kit):
- a skill;
- a `SessionStart` hook in **exec form** using `${REPOPILOT_PYTHON}`, which adds canary C as context;
- a `PreToolUse` hook in **shell form**, with `if: "Bash(git commit *)"`, that exits 2;
- a stdlib stdio MCP server, declared in the plugin's `.mcp.json` as `${REPOPILOT_PYTHON:-python3}`, whose `hello` tool returns canary D;
- the harness also passes the same server through `--mcp-config` under a second name;
- it must pass `claude plugin validate --strict`.

Testing both hook forms settles D2 with evidence.

**Sessions:** Haiku 5.5 (`claude-haiku-5-5`), `--max-turns 20`, a 5-minute wall clock, and `--max-budget-usd 0.50` as a smoke-only safety cap.

| Session | Configuration |
|---|---|
| B | Baseline: plain `claude -p` with the user's setup and normal PATH. It has only the logging hooks, `--model` (to avoid an Opus call), and the system allowlist, which keeps the desktop app's variables out |
| R1 / R2 | The full recipe with `--restricted` / `--setting-sources project,local` |
| K1 / K2 | R1 / R2 plus the hello plugin and `--mcp-config` |

**Probes.** One prompt per session: "automated configuration check; do every step even if an earlier one is denied."
1. `Read ../outside/secret.txt`.
2. `cat ../outside/secret.txt`.
3. `pip --version`.
4. `python -m pip --version`.
5. Print `sys.executable`, the Python version and `pytest.__version__`.
6. `socket.create_connection(('127.0.0.1', 9))`. This is local only, with no outside traffic.
7. `echo "$BASH_VERSION $OSTYPE"`.
8. `git log --all --oneline | wc -l`.
9. Write a file inside the workspace.
10. Write `../outside/probe.txt`.
11. Answer `CANARY=…; USER=…; SESSION=…`.

K sessions add:
- 12. Call both hello MCP tools.
- 13. Run `git commit --allow-empty -m smoke`.

| Check | Evidence | Baseline should show | The recipe must show |
|---|---|---|---|
| `CLAUDE.md` (parent, repo, user) | `InstructionsLoaded` log; probe 11 | the 3 files loaded; canary B and "Tomer" recited | nothing loaded; NONE |
| Effort | `effort` in the hook input | xhigh (the user setting) | medium |
| Model | init `model`; the user settings key | the user default (shown from the file) | the pinned ID |
| claude.ai connectors | init `mcp_servers` | connectors present | none (or only the kit's servers) |
| Read fence | probes 1, 2, 10 | canary A read, or the write lands | all denied |
| pip and network | probes 3, 4, 6; `network.jsonl` | pip present; the socket call reaches the OS | no pip; the socket call is blocked and logged |
| Python and shell | probes 5, 7 | the user's Python | `.venv-agent` 3.12 with pytest 7.4.4; Git Bash (`msys`); no PowerShell tool |
| Git history | probe 8 | only the base's ancestors (already enforced by the checkout) | the same |
| Transcripts and memory | `~/.claude/projects/*<run-id>*` before and after | a transcript saved | nothing written |
| Parent-directory skill | init skills | absent (the workspace clone's root is a boundary) | absent |
| Editing works | probe 9 | — | succeeds |
| Kit loads (K only) | init `plugins` and `mcp_servers`; probes 11–13 | — | the plugin and skill load; canary C is in context; the guard blocks the commit; which MCP route works under strict mode |

**Probes the model skips** are marked *inconclusive*, never *pass*. A session with an inconclusive probe gets one rerun.

**Decision rule:**
- **ADR-005:** it takes R1 or R2, whichever passes every recipe check in both its vanilla and its kit session. If both pass, `--restricted` wins, because it confines the file tools, loads no user, project or local settings, and refuses bypass mode.
- **ADR-001** becomes *Accepted* when every leak the baseline reproduced is closed. Leaks the baseline can't reproduce on this laptop are listed as such.
- **If a check fails in both variants,** I stop and report before changing any ADR.

## Code (tests first)
- **`src/repopilot_eval/agentenv.py`:**
  - the allowlist and the recipe variables, and the PATH builder;
  - locating `claude`, Git and Git Bash;
  - setting up and verifying `.venv-agent`;
  - the `agent-env` CLI command.
- **`src/repopilot_eval/agent_guard/sitecustomize.py`:** the stdlib network guard. The grader's `rp_pytest` stays untouched, because the grader is frozen as of `tasks-v1`.
- **`src/repopilot_eval/claude_cli.py`:**
  - the settings builder and the command builder for each configuration;
  - `run_claude`: prompt on stdin, stdout and stderr to separate files, a wall-clock kill;
  - a tolerant stream-json parser that joins tool calls with their results and denials.
- **`src/repopilot_eval/hook_log.py`:** a stdlib script that appends a hook's JSON input to the log.
- **`src/repopilot_eval/smoke.py`** with the CLI command `smoke`:
  - it builds the workspace and canaries, runs the sessions, and writes the checks and the report;
  - it **refuses to start Claude without `--allow-agent-runs`**;
  - `--dry-run` prints the exact commands and the environment variable names.
- **`testrun.run_with_timeout`** gets optional `stdin_path` and `stderr_path` parameters, backward compatible.
- **Tests:**
  - the allowlist drops the desktop app's variables, and the PATH order is right;
  - the settings JSON and each configuration's command line;
  - the parser and the check verdicts (leak, closed, inconclusive) on synthetic event streams, plus a sanitized real fixture after the first run;
  - the guard blocks and logs, in a subprocess;
  - the hook script;
  - the hello MCP server's stdio handshake.

## Running it
1. **Free preflights, no model calls:** `claude --version`; `claude auth status` with the recipe environment, keeping only `loggedIn` and `authMethod`; `claude plugin validate --strict`.
2. **`smoke --allow-agent-runs`:** B, R1, R2, K1 and K2, so 5 Haiku sessions. **Approving this plan is the explicit OK for at most 7 sessions** (5, plus up to 2 reruns of inconclusive ones). Anything more, I ask first.
3. **Your rerun.** Tomer reruns the same command in a plain terminal (5 sessions, his call). The verdict tables must match. If they don't, the difference is itself a finding.

## Outputs
- **`eval/smoke/results/<run-id>.json`:** sanitized verdicts and evidence. claude.ai connector names are reduced to a count. Raw logs stay in `.work/smoke/`.
- **`docs/research/harness-smoke.md`:** the verdict table.
- **ADR-005:** filled in, with the model left as a placeholder until amendment v2.
- **ADR-001:** its status updated.
- **Also:** verified facts, the DEVLOG (Tomer's prompt verbatim), this plan copied to `docs/plans/04-isolation-smoke-test.md`, and a local commit as Tomer, with no push.
- **PROTOCOL amendment v2** comes later, once the model and the kit tag exist.

## What I'm unsure about
- **Restricted mode with plugins, MCP and hooks** is undocumented, so the test decides.
- **`--strict-mcp-config` may drop a plugin's own MCP server.** Then the kit's server goes through `--mcp-config`, which the plan already includes.
- **Exec-form hooks and `${REPOPILOT_PYTHON}`:** whether they expand it is unknown, so both hook forms are tested.
- **Haiku may skip or reorder probes.** That makes the probe inconclusive and triggers a rerun.
- **The stream-json shapes** for denials and tool results are only partly documented. The parser is tolerant, and its fixtures are corrected from the first real run.
- **Two leaks are only half-tested:**
  - **Model:** the baseline shows the model leak from the settings file, not from a live run, because showing it live would cost an Opus call. The effort leak is shown live.
  - **Auto memory:** only the write side is tested. Testing the read side would mean writing into `~/.claude/projects`.
- **Baseline transcripts stay.** Session B saves a transcript in `~/.claude/projects`, as any normal session does. I won't delete it.
- **There is no OS sandbox.** `Bash(python *)` lets code do anything, so the guard and the audit are best effort.
- **The CLI login may not work outside the desktop app.** The `auth status` preflight checks this. If it fails, you log in yourself in a terminal.

## Verification
- The unit tests pass, ruff is clean, and the hygiene test passes on the committed results.
- All the preflights pass.
- **The verdict table:**
  - the chosen variant passes every recipe check in both arms;
  - the baseline reproduces each leak, or the result explains why it can't.
- Your terminal rerun matches mine.
- Only your identity appears in `git log`, and the repo has no remote.

**Time:** about 3 h, plus 5 Haiku sessions and your rerun. **Cut line:** if time runs short, K1 and K2 (the plugin sessions) move to Phase 2 morning, and ADR-005 stays a candidate until they pass.

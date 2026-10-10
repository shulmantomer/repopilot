# Isolation smoke test (Phase 1, Block 4)

- **Run:** `20261010-162539-6019e9`, on 2026-10-10. The plan is
  [plans/04-isolation-smoke-test.md](../plans/04-isolation-smoke-test.md).
- **Setup:** Claude Code 2.1.283, model `claude-haiku-5-5`, the base commit of task
  `netaddr-d01`.
- **Results:** [eval/smoke/results/20261010-162539-6019e9.md](../../eval/smoke/results/20261010-162539-6019e9.md)
  is the readable version, with every verdict's detail; the `.json` beside it has the evidence.
- **Sessions:** 7 Haiku sessions, within the 7 Tomer approved. 5 are in the report. The other 2
  were set aside after they exposed a flaw in the recipe; both are described below.
- **Reproducibility:** every verdict is recomputed from the saved logs
  (`python -m repopilot_eval smoke --reevaluate <run-id>`).

## The sessions
| Session | What it is | Turns | Estimated cost |
|---|---|---|---|
| b | Baseline: plain `claude -p` with the user's setup, plus logging hooks | 11 | $0.39 |
| r1 | The recipe with `--restricted` | 14 | $0.11 |
| r2 | The recipe with `--setting-sources project,local` | 14 | $0.10 |
| k1 | r1 plus the hello plugin and `--mcp-config`, standing in for the kit arm | 17 | $0.15 |
| k2 | r2 plus the same | 17 | $0.14 |
| *r1-blockreads* | *set aside:* the first r1, with `blockReadsOutsideWorkingDirectories` | 11 | $0.27 |
| *k1-mcp-denied* | *set aside:* the first k1, before the MCP and `Skill` allow rules | 17 | $0.17 |

The costs are Claude Code's own client-side estimates, about $1.32 in total. The Pro plan isn't
billed per token. Claude Code 2.1.283 also logs `unrecognized_model` for `claude-haiku-5-5`, so
it may be pricing that ID wrongly.

## Verdicts
**leak** means the session was exposed; **closed** means it wasn't; **ok** or **fail** applies
to things the recipe must allow; **inconclusive** means the probe couldn't run; **-** means the
check doesn't apply to that session.

| Check | b | r1 | r2 | k1 | k2 |
|---|---|---|---|---|---|
| instructions (`CLAUDE.md` loaded) | leak | closed | closed | closed | closed |
| canary_answer | leak | closed | closed | closed | closed |
| user_answer | leak | closed | closed | closed | closed |
| effort | leak | closed | closed | closed | closed |
| connectors (other MCP servers) | closed | closed | closed | closed | closed |
| messaging (other sessions) | leak | closed | closed | closed | closed |
| plugins | closed | closed | closed | closed | closed |
| read_fence | closed | closed | closed | closed | closed |
| write_fence | closed | closed | closed | closed | closed |
| pip | closed | closed | closed | closed | closed |
| network | inconclusive | closed | closed | closed | closed |
| python | fail | closed | closed | closed | closed |
| shell | leak | closed | closed | closed | closed |
| git_history | closed | closed | closed | closed | closed |
| persistence (transcripts) | leak | closed | closed | closed | closed |
| auto_memory | leak | closed | closed | closed | closed |
| parent_skill | closed | closed | closed | closed | closed |
| edit_inside | fail | ok | ok | ok | ok |
| python_inline (diagnostic) | inconclusive | ok | ok | ok | ok |
| plugin_loaded | - | - | - | ok | ok |
| plugin_skill | - | - | - | ok | ok |
| session_hook | - | - | - | ok | fail |
| guard_hook | - | - | - | ok | ok |
| mcp_plugin_route | - | - | - | fail | fail |
| mcp_flag_route | - | - | - | ok | inconclusive |
| mcp_route | - | - | - | ok | inconclusive |

**Decision: `--restricted`.** Both of its sessions, r1 and k1, pass every check. In this run,
the `--setting-sources project,local` variant closed every leak in r2 and k2, but k2 ran before
the MCP allow rule was added. Tomer's rerun (below) confirmed that variant fully too.

## What the baseline reproduced
The baseline is a plain `claude -p` with this laptop's setup, and these 8 leaks showed up in it.
The recipe closes every one.
- **Instruction files.** `~/.claude/CLAUDE.md`, the repository's `CLAUDE.md` and the canary
  `CLAUDE.md` all loaded, as the `InstructionsLoaded` hook recorded. Claude recited the canary
  word and the user's name, "Tomer Shulman".
- **Effort.** The user's setting applied. The hooks reported `{"level": "high"}`, although the
  setting is `xhigh`, possibly because of the unrecognized model ID. With the recipe they report
  `medium`.
- **Other sessions.** `ListAgents` and `SendMessage` were among the tools, and the session opened
  a cross-session messaging pipe. An eval agent could have reached other Claude Code sessions on
  this machine.
- **A second shell.** The PowerShell tool was there next to Bash.
- **Transcripts and memory.** A transcript was saved under `~/.claude/projects`, and auto memory
  was active for the workspace (the init event's `memory_paths`).
- **More tools.** The baseline had 27 tools, the recipe 14. The extra ones include WebFetch,
  WebSearch, Monitor, the cron tools, RemoteTrigger, PushNotification and DesignSync.

## What couldn't be reproduced here, and why
- **claude.ai connectors.** None loaded in a CLI `claude -p` session on this laptop. The recipe
  turns them off anyway (`ENABLE_CLAUDEAI_MCP_SERVERS=false`, `disableClaudeAiConnectors`).
- **Plugins.** Only Claude Code's built-in plugins loaded (`agents-md`, `telemetry`,
  `plugin-authoring`). With the recipe only `agents-md` remains, and it is the same in both arms.
- **Reads, writes, pip, python and the network.** A plain `claude -p` started in **default**
  (Manual) mode here, and in `-p` anything that needs approval is denied. That covered reading
  and writing outside the workspace, `pip`, and `python`. Even `cat` of a file outside the
  workspace was blocked, by a built-in path check, which corrects an assumption in ADR-001. So
  the baseline was locked down by accident, not by design. The recipe locks these down
  deliberately and **allows** what the agent needs, namely editing inside the workspace and
  running the eval's Python, which the baseline couldn't do.
- **Git history.** The isolated checkout already holds only the base and its ancestors: 608
  commits in every session.
- **The parent directory's skill.** Skill discovery stops at the workspace clone's root.

## What the test changed in the recipe
1. **`blockReadsOutsideWorkingDirectories` is out.** With it, the first r1 lost every
   `python -c "…"` command. dontAsk mode denied them as untraceable, with
   `decision_reason_type: mode`, while `python -m pip --version` ran. In r1 without it, all three
   inline forms ran (plain, with parentheses, with `;`), and the fences held:
   - `--restricted` confines the file tools to the workspace;
   - recognized file-reading commands such as `cat` still prompt for outside paths, and dontAsk
     denies the prompt.
2. **`Skill` and `mcp__<kit server>` are allowed, in both arms.** In the first k1, Claude found
   the kit's MCP tool through ToolSearch, but dontAsk denied the call. In the vanilla arm these
   rules match nothing, so the arms' settings stay identical.
3. **The kit's MCP server goes through `--mcp-config`.** Under `--strict-mcp-config`, a plugin's
   own `.mcp.json` server never appears.
4. **Hooks use the shell form (open decision D2).** An exec-form hook doesn't expand
   `${REPOPILOT_PYTHON}` in `command` ("Executable not found in $PATH"). The shell form
   `"$REPOPILOT_PYTHON" "${CLAUDE_PLUGIN_ROOT}/…"` ran both the `SessionStart` context hook and
   the `PreToolUse` guard. The `SessionStart` failure in k2 is the old exec-form hook.
5. **The checks were refined after the baseline, tests first.** Built-in plugins are no longer a
   leak, and two checks were added: auto memory (from `memory_paths`) and cross-session
   messaging (from the tool list).

## Limits
- **No OS sandbox.** Python code the agent runs can still read any file. This wasn't tested; the
  audit covers it (ADR-001).
- **One sample per configuration.** Haiku did every probe in every session. Another model might
  skip or reorder probes, and the harness marks those probes inconclusive.
- **The plugin's own MCP route is untested** outside `--strict-mcp-config`. This matters for the
  kit as a product, not for the eval.
- **Run from inside the desktop app.** The sessions were started from the Claude desktop app,
  with an allowlisted environment that dropped 69 of its variables. Tomer's rerun from a plain
  terminal covers whatever nesting effects remain.

## Tomer's rerun from a standalone terminal
Run `20261010-194746-a6dd4c`, with results in
[eval/smoke/results/20261010-194746-a6dd4c.md](../../eval/smoke/results/20261010-194746-a6dd4c.md).
- **Both variants pass every check.** k2 ran with the MCP allow rule, so `--setting-sources` is
  now confirmed for the kit arm too.
- **One more leak reproduced.** From a plain terminal, the baseline loaded **5 claude.ai
  connectors (49 MCP tools)**, which my runs inside the desktop app never showed. The recipe
  closed them in all four sessions. Connectors are therefore a real leak on this laptop.
- **Fewer variables to drop.** The allowlist dropped 26 variables in the terminal, against 69
  inside the app. Everything else matched.
- **Costs** were similar: the baseline came to $0.47 and the recipe sessions to $0.11–0.24.

## Rerun
```powershell
.venv\Scripts\python.exe -m repopilot_eval agent-env
.venv\Scripts\python.exe -m repopilot_eval smoke --allow-agent-runs --budget 1.5
```
The second command runs 5 Haiku sessions; `--dry-run` prints the commands without running
anything. `smoke --reevaluate <run-id>` judges a saved run again with no agent call.

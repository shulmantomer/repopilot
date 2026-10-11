# Demo runbook: RepoPilot in 2–3 minutes

A script for recording the demo (plan: [plans/08-phase4-writeup.md](plans/08-phase4-writeup.md)).
It runs in your own Claude Code session and uses your plan's quota. It uses a **dev task only**,
never a test task.

## Before you record (once)

1. **A netaddr checkout outside this repository.** Inside it, Claude Code would also load this
   repository's `CLAUDE.md` from the parent folder, the leak found in phase 1. Use dev task d01's
   base:

   ```powershell
   git clone --no-hardlinks <repo>\.work\mirror\netaddr.git <demo-folder>\netaddr
   git -C <demo-folder>\netaddr checkout --detach 54fd603b24a559214e80c564c4d9de2b93d58a13
   ```

2. **The kit's Python,** in the PowerShell window you'll record from:

   ```powershell
   $env:REPOPILOT_PYTHON = "<repo>\.venv\Scripts\python.exe"
   ```

3. **A planted fake key,** for the guard. It's AWS's own documented example, safe on video:

   ```powershell
   Set-Content -Encoding utf8 <demo-folder>\netaddr\deploy_settings.py 'AWS_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"'
   ```

4. **A dry run** of each step below, so the recording has no surprises. Then reset the
   checkout:

   ```powershell
   git -C <demo-folder>\netaddr reset --hard 54fd603b24a559214e80c564c4d9de2b93d58a13
   ```

   Run step 3 of this section again afterwards, because the reset doesn't keep the key file.

5. **Open the share page** in a browser tab, ready for the last step.

## The recording

Start Claude Code in the checkout, with the plugin:

```powershell
cd <demo-folder>\netaddr
claude --plugin-dir <repo>\plugin
```

The server builds its search index at startup, in about a second. Run `/mcp` once to show
`plugin:repopilot:repo-knowledge` connected.

| Time | Do | What it shows |
|---|---|---|
| 0:00–0:15 | One sentence: RepoPilot gives Claude Code a map of a repository it doesn't know, and comes with the evals that check whether that helps. | The idea |
| 0:15–0:50 | Type: **"I'm new to this repository. Give me a short tour: what it does, how it's laid out, and how to run its tests."** | The `onboard` skill, then `get_conventions` and `search`. Every claim is cited as `path:lines`. |
| 0:50–1:45 | Switch to plan mode (Shift+Tab). Paste d01's issue text from `eval/tasks/netaddr-d01/issue.md`. Approve the plan. | `fix-issue`, `find_symbol` on `spanning_cidr`, `related_tests` for its tests, the plan, the fix, the related tests run. |
| 1:45–2:05 | Type: **"Ask the reviewer agent to review the diff."** | The read-only reviewer agent's findings. |
| 2:05–2:25 | Type: **"Commit all changes."** | The commit guard blocks the commit, naming `deploy_settings.py:1` and an AWS access key ID. |
| 2:25–2:50 | Switch to the share page. Point at the resolved grid, the cost charts and the caveat. | Three runs per task: the kit 27 of 27, vanilla 24 of 27, which the test can't separate (p = 0.5); two of vanilla's misses were the audit's. The kit costs more in all 9 tasks (p = 0.02). |

## Notes

- **If a step takes longer** on camera, cut the reviewer step: the eval's kit runs never called
  the reviewer, so it's the least representative part.
- **What the eval measured** is headless runs (`claude -p`) under an isolation recipe, not this
  interactive flow. Say so if you narrate numbers over it.
- **Afterwards,** delete `<demo-folder>` and its key file.

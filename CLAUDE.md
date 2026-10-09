# RepoPilot: rules for working on this repository

RepoPilot is a Claude Code kit: a "repo-knowledge" MCP server, a plugin, and the evals that
measure them. This file holds the rules for *building* RepoPilot. It is not part of the kit,
and eval runs must never load it: they set `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` (ADR-001 in
`docs/decisions.md`).

## Environment (Windows 10, no GPU)
- The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter.
- Create the venv with `py -3.12 -m venv .venv`, then run `.venv\Scripts\python.exe` and
  `.venv\Scripts\pytest.exe`.
- Never run bare `bash`: on this laptop it resolves to the WSL launcher, not Git Bash.
- Tests: `.venv\Scripts\pytest.exe`. Lint: `.venv\Scripts\python.exe -m ruff check .`
- Line endings are LF everywhere (`.gitattributes`, and `core.autocrlf=false` in this repo).
  Eval task checkouts also use `core.autocrlf=false`, because patches must stay byte-exact.

## How we work
- Plan before code, for every component: plan mode, Tomer approves, then the plan is copied to
  `docs/plans/NN-<name>.md`.
- Deterministic code gets unit tests first.
- After every work block, append to `docs/DEVLOG.md`: Tomer's prompt (verbatim), what Claude did,
  what went wrong and how it was caught, and the decisions (with ADR numbers).
- Verify facts against real sources (the netaddr repo, the Claude Code docs) before building on
  them, and record them in `docs/research/verified-facts.md`. Say what is uncertain; don't guess.
- Record architecture decisions in `docs/decisions.md`.

## Identity and paths
- Every commit is authored and committed as Tomer Shulman <tshulman5@gmail.com>, set in the
  repo-local git config (the laptop is shared).
- Code, docs and configs use only paths inside this repository. No absolute paths from the user
  profile: sanitize logs before committing. `tests/test_repo_hygiene.py` enforces both rules.

## Eval rules
- Never start agent runs (`claude -p`, `claude plugin eval`) without Tomer's explicit OK; the
  Claude Pro quota is small.
- `eval/tasks/` is frozen once tagged `tasks-v1`; any change needs a new ADR.
- Iterate on the kit with dev tasks only, never with test tasks, and tag the kit before test runs.
- `claude plugin eval` always runs with `--no-publish`.

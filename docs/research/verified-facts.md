# Verified facts

These are the facts the plans depend on, each with its source. They were checked on
2026-10-09, and the sections [Added in Block 2](#added-in-block-2-2026-10-10),
[Added in Block 3](#added-in-block-3-2026-10-10) and
[Added in Block 4](#added-in-block-4-2026-10-10) on 2026-10-10.

Source labels:
- **docs:** the Claude Code documentation pages named in each section.
- **API:** the GitHub REST API, queried through `gh api`.
- **mirror:** the local bare clone of netaddr in `.work/mirror/netaddr.git` (gitignored).
- **local:** a command run on the development laptop.

Claude Code facts were checked against the docs while **Claude Code 2.1.283** was installed.
Re-check them if Claude Code updates before the eval runs.

## Corrections: what turned out different from what was assumed
| Assumption | What the source shows | Source |
|---|---|---|
| The draft invented `--permission-prompts none` | The flag exists, since v2.1.259 | docs: CLI reference |
| `--bare` is the way to isolate scripted runs | Bare mode never reads the OAuth/subscription login; it needs an API key | docs: headless |
| CI can use `actions/checkout@v4` and `actions/setup-python@v5` | Both run on the deprecated Node 20. The current majors are v7 (Node 24), both released 2026-07-20 | API |
| netaddr has "34 test files" | `netaddr/tests/` holds 34 files, 32 of them Python (at `2c89b344a8`) | mirror |
| Commit dates from the API match `git log` | The API reports UTC, `git log` the author's timezone, so 3 of the 11 candidates differ by one day | API vs mirror |

## Claude Code
### CLI and headless mode
Docs: [CLI reference](https://code.claude.com/docs/en/cli-reference),
[headless mode](https://code.claude.com/docs/en/headless).
- **Flags that exist:** `--permission-prompts none`, `--permission-mode`, `--strict-mcp-config`,
  `--mcp-config`, `--plugin-dir`, `--output-format stream-json` (used with `--verbose`),
  `--json-schema`, `--max-turns`, `--max-budget-usd`, `--effort`, `--model`, `--tools`,
  `--allowedTools`, `--disallowedTools`, `--setting-sources` (`user`, `project`, `local`),
  `--settings`, `--no-session-persistence`, `--include-hook-events`, `--restricted` (v2.1.248+),
  `--safe-mode`, `--bare`.
- **`--permission-mode`** accepts `default` (alias `manual`), `acceptEdits`, `plan`, `auto`,
  `dontAsk` and `bypassPermissions`. If nothing sets a mode, a `-p` run can start in `auto`, so
  pass one explicitly.
- **`dontAsk`** denies every call that would otherwise prompt. File reads in the working
  directories, the built-in read-only commands, and calls covered by allow rules still run.
- **`--permission-prompts none`** denies anything that would prompt and tells Claude not to
  retry. It also removes `AskUserQuestion`. Denials appear as `permission_denied` stream events
  and in the result's `permission_denials`.
- **`--bare`** skips the auto-discovery of hooks, skills, plugins, MCP servers, auto memory and
  `CLAUDE.md`. It never reads OAuth credentials or the keychain, so it needs `ANTHROPIC_API_KEY`
  or an `apiKeyHelper`. The docs say it will become the default for `-p` in a future release.
- **`--restricted`** is described for evaluation harnesses on shared machines:
  - it removes the command-running tools and WebFetch unless they are named in `--tools`;
  - it confines file tools to the working directories;
  - it loads only managed settings and `--settings`.

  Its interaction with plugins, MCP and `CLAUDE.md` is **not documented**; the Phase 1 smoke test
  checks it.
- **The `system/init` stream event** reports the model, tools, `mcp_servers` (name and status),
  `mcp_server_errors`, `plugins` (name and path) and `plugin_errors`.
- **Skills in `-p` mode:** a skill the user would invoke runs when `/skill-name` is in the
  prompt string.

### Memory and `CLAUDE.md`
Docs: [memory](https://code.claude.com/docs/en/memory).
- **Where `CLAUDE.md` loads from:** `CLAUDE.md` and `CLAUDE.local.md` load from the working
  directory and every directory above it. Files in subdirectories load on demand.
  `~/.claude/CLAUDE.md` is the user-level file.
- **Excluding files:** `claudeMdExcludes` takes glob patterns matched against absolute paths,
  and works at any settings layer.
- **Auto memory** is on by default. Disable it with `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` or the
  setting `autoMemoryEnabled: false`.
- **`InstructionsLoaded` hooks** can log which instruction files load and why.

### Permissions
Docs: [permissions](https://code.claude.com/docs/en/permissions).
- **File tools:** read-only file tools need no approval inside the working directory and any
  additional directories.
- **The built-in read-only command set** runs without a prompt in every mode: `ls`, `cat`,
  `echo`, `pwd`, `head`, `tail`, `grep`, `find`, `wc`, `which`, `diff`, `stat`, `du`, `cd`,
  and read-only `git`. This holds even outside the working directories, unless
  `permissions.blockReadsOutsideWorkingDirectories` is set.
- **Compound commands:** they are split on `&&`, `||`, `;`, `|`, `|&`, `&` and newlines. Each
  part must match an allow rule on its own.
- **PowerShell rules** use the same shape as Bash rules, and aliases are canonicalized.
- **WebFetch** to a built-in set of preapproved documentation domains needs no approval.

### Environment variables
Docs: [environment variables](https://code.claude.com/docs/en/env-vars).
- **`CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`** stops every `CLAUDE.md` loading: user, project, and
  auto memory files.
- **`CLAUDE_CODE_EFFORT_LEVEL`** takes precedence over `--effort` and the effort settings.
- **`CLAUDE_CODE_RESTRICTED=1`** is the same as `--restricted`.
- **`CLAUDE_CODE_GIT_BASH_PATH`** (Windows only) is the path to Git Bash's `bash.exe`.
- **`CLAUDE_CODE_OAUTH_TOKEN`** is a subscription token for automated environments, created
  with `claude setup-token`.
- **`BASH_DEFAULT_TIMEOUT_MS`** sets the Bash and PowerShell command timeout (default 120000).
- **Not confirmed:** `DISABLE_AUTOUPDATER` and `ENABLE_CLAUDEAI_MCP_SERVERS` were not in the
  part of the page that was read. Check them before relying on them.

### Hooks
Docs: [hooks](https://code.claude.com/docs/en/hooks).
- **Which shell runs a hook:** shell-form commands run in Git Bash on Windows (PowerShell when
  Git Bash is missing), and in `sh` elsewhere. A per-hook `"shell"` field selects `"bash"` or
  `"powershell"`.
- **Exec form:** with `"args"` there is no shell, and each argument is passed as-is. On Windows
  it needs a real executable; `.cmd` and `.bat` shims don't run.
- **Placeholders:** `${CLAUDE_PLUGIN_ROOT}`, `${CLAUDE_PLUGIN_DATA}` and `${CLAUDE_PROJECT_DIR}`
  are substituted, and also exported to the hook process.
- **PreToolUse exit codes:** exit 2 blocks the call, and Claude sees the JSON reason or stderr.
  Other non-zero exits don't block. Exit 0 with JSON can return a `permissionDecision` of
  `allow`, `deny`, `ask` or `defer`.
- **The `if` filter:** a handler can use one permission rule such as `Bash(git commit *)`. It is
  best-effort.
- **Timeouts:** command hooks default to 600 s. **A PreToolUse command hook that times out does
  not block the call.**
- **Events include** `SessionStart`, `PreToolUse`, `PostToolUse`, `Stop`, `InstructionsLoaded`
  and `SessionEnd`, among others.

### Plugins
Docs: [plugin reference](https://code.claude.com/docs/en/plugins-reference).
- **The manifest** at `.claude-plugin/plugin.json` is optional. Only `name` is required, in
  kebab-case.
- **Default component locations:** `skills/<name>/SKILL.md`, `agents/*.md`, `hooks/hooks.json`
  (with a top-level `"hooks"` wrapper), `.mcp.json`, and `bin/` (put on the Bash tool's `PATH`).
- **Not loaded:** a `CLAUDE.md` at the plugin root is not loaded; put instructions in a skill.
- **Naming:** components are namespaced as `plugin:component`. Plugin MCP tools are named
  `mcp__plugin_<plugin>_<server>__<tool>` (per the plugin-evals docs).
- **`${CLAUDE_PLUGIN_ROOT}`** is substituted in MCP `command`, `args` and `env`, using forward
  slashes on Windows.
- **Validation:** `claude plugin validate [--strict]` checks manifests, hooks and MCP configs.

### `claude plugin eval`
Docs: [plugin evals](https://code.claude.com/docs/en/plugin-evals).
- **Requirements:** Claude Code v2.1.269 or later. It uses the normal login, so a subscription
  works.
- **Arms and runs:** every case runs with the plugin and without it. The report shows the
  difference as Δ. By default each case runs 3 times per arm.
- **Isolation:** each run gets a temporary home directory, working directory and Claude Code
  config. No user settings, `CLAUDE.md`, memory or other plugins load, and the agent can't
  read the case files.
- **Graders:** `regex`, `tool_used`, `tool_order`, `file_exists`, `llm` and `baseline`. **There
  are no custom-code graders.**
- **Shell access:** a Bash or PowerShell grant needs an OS sandbox. **Native Windows has none**,
  so such runs are refused; use WSL2.
- **MCP servers:** real ones start only with `--mocks off` or `--allow-real-servers`, and their
  tools need an `--allow-tools` grant.
- **Output:** results go to `aggregate-result.json` (schemaVersion 1). Exit codes are 0, 1, 2
  and 130.
- **Publishing:** when signed in to claude.ai, the report is published as a private artifact
  unless `--no-publish` is passed.
- **Availability:** Anthropic can switch the command off server-side.

## netaddr
| Fact | Value | Source |
|---|---|---|
| Default branch | `master`, 811 commits, head `d340feab54` (2024-05-29) | API, mirror |
| Last push to the repository | 2024-07-05 (dependabot branches; `master` unchanged since May 2024) | API |
| Size | about 18 MB per the API; the bare mirror is 16.4 MB on disk | API, mirror |
| Move to `pyproject.toml` | `095b0af936`, 2024-01-03 | mirror |
| `pytest.ini` | `addopts = --doctest-modules --doctest-glob="*.rst"` | mirror |
| `.gitattributes` | `* -text`, since `e58e49c35b` (2020-06-14) | mirror |
| Dev pins | `pytest==7.4.4`, `pytest-cov==4.1.0`, `coverage==6.5.0` | mirror |
| License | BSD-style (`LICENSE.rst`); GitHub reports NOASSERTION | API |
| The draft's 11 SHAs | all exist on `master`, each with one parent, subjects as in the draft | mirror |
| Linked issues | #384 fixes #383, #375 fixes #374, #364 fixes #250, #361 fixes #155; #371, #356, #370 and #377 link no issue | API |
| `10ac74778c` | deletes tests only (`+0/-8` in `test_ip_v4.py`) | API |

### Candidate pool after the move to `pyproject.toml`
`master` has 112 non-merge commits after `095b0af936`. 20 of them change both netaddr source
(`.py` outside `netaddr/tests/`) and `netaddr/tests/`. The scan ran on the mirror with
`git diff-tree --numstat`, and line counts are added and removed lines. Only the 10 bug fixes
form the test pool (ADR-004). The 2–3 dev tasks will come from 2023 history.

| Commit | Date | Source | Tests | Subject | Role |
|---|---|---|---|---|---|
| `71c34bf33f` | 2024-01-03 | +5/-50 | +0/-57 | Cleanup Python 2-only dunder methods | not a fix (cleanup) |
| `5defa63719` | 2024-01-03 | +572/-439 | +780/-425 | Format the code with Ruff | not a fix (formatting) |
| `3644adaa75` | 2024-02-08 | +4/-1 | +6/-8 | Reject IPv4 leading zeros in INET_PTON parsing mode | **candidate**, high spec risk |
| `4b23f4f75e` | 2024-02-09 | +3/-12 | +0/-5 | Remove flag shorthands as planned before | not a fix (removal) |
| `95bd1f4610` | 2024-02-09 | +14/-14 | +27/-28 | Make IPv4 parsing more restrictive by default | not a fix (policy change) |
| `cc42742247` | 2024-02-09 | +10/-37 | +0/-11 | Drop implicit_prefix support in IPNetwork | not a fix (removal) |
| `445c3141eb` | 2024-02-09 | +6/-6 | +13/-5 | Return False when passing empty strings to valid_{ipv4,ipv6} | **candidate**, medium spec risk |
| `711aef87ec` | 2024-02-09 | +4/-13 | +1/-0 | Make ipv4.valid_str (AKA valid_ipv6) match IPAddress strictness | not a fix (behaviour change) |
| `9062109055` | 2024-02-10 | +0/-63 | +17/-24 | Remove the IPAddress.is_private method | not a fix (removal) |
| `c6996d82c5` | 2024-02-10 | +1/-1 | +6/-0 | Fix dialect handling in EUI during copy-construction | **candidate** |
| `47a63be558` | 2024-02-10 | +2/-3 | +4/-0 | Fix IPNetwork(...) in IPrange(...) false negatives | **candidate** |
| `5c64b69bd2` | 2024-02-14 | +4/-1 | +4/-0 | Fix a few IPNetwork slicing edge cases | **candidate** |
| `10ac74778c` | 2024-02-14 | +5/-9 | +0/-8 | Fix unintentionally accepting partial IPv4 addresses in IPNetwork | excluded: only deletes tests |
| `cd351598e5` | 2024-02-17 | +4/-4 | +13/-2 | Improve the exceptions raised by fbsocket's inet_pton | **candidate**, high spec risk |
| `d39b7d1242` | 2024-02-17 | +8/-7 | +0/-6 | Handle IP parsing errors more precisely | not a fix (refactor; deletes tests) |
| `bf36065b72` | 2024-02-18 | +4/-0 | +32/-0 | valid_ipN: Raise TypeError for non string value | **candidate**, high spec risk |
| `2c89b344a8` | 2024-02-19 | +3/-0 | +4/-0 | Fix NOHOST flag on IPNetwork copy constructor | **candidate** |
| `75dfc480c0` | 2024-05-21 | +2/-0 | +11/-2 | Fix IPv6 parsing with ZEROFILL enabled | **candidate** |
| `d2f5d054c4` | 2024-05-27 | +17/-5 | +8/-0 | IPNetwork: Allow partial addresses (again) | **candidate**, high spec risk (new API) |
| `88b9455e81` | 2024-05-28 | +9/-7 | +4/-4 | Tune the partial network expansion flag | not a fix (API tweak to `d2f5d054c4`) |

Two observations for Block 2:
- **`75dfc480c0` is a regression fix.** Its PR names `d39b7d1242` as the commit that broke it.
  That is the kind of "why" the git-history index should surface.
- **`88b9455e81` changed the API one day after `d2f5d054c4` added it.** The task built from
  `d2f5d054c4` must therefore use the API as it was at that commit.

## Development laptop
- **Python:** `py -3.12` is Python 3.12.10. The project requires Python >= 3.12 isolated within
  a virtual environment (.venv). All commands must run explicitly via the venv interpreter.
- **Shell:** bare `bash` resolves to the WSL launcher in `System32`, not Git Bash.
- **git:** 2.53.0.windows.3, with `core.autocrlf=true` set globally and system-wide. The global
  identity is Tomer Shulman.
- **Other tools:** Claude Code 2.1.283 (native install). gh 2.98.0, logged in as `shulmantomer`
  with scopes `gist`, `read:org`, `repo` and `workflow`. `uv` is not installed.
- **User-level Claude Code config that eval runs must not inherit:**
  - personal `~/.claude/CLAUDE.md` instructions;
  - `effortLevel: xhigh`, `model: claude-opus-4-7` and `autoUpdatesChannel: latest`;
  - broad permission allow rules such as `PowerShell(pip *)` and `Bash(python -c ' *)`.

  No plugins are installed.
- **Git Bash:** it can run a program given as a backslash Windows path, which the CI workflow
  relies on. Checked with `"C:\Program Files\Git\cmd\git.exe" --version`.

## GitHub Actions
| Action | Latest release | Runtime of the major tag used |
|---|---|---|
| `actions/checkout` | v7.0.1 (2026-07-20) | `v7`: node24 (`v4`: node20) |
| `actions/setup-python` | v7.0.0 (2026-07-20) | `v7`: node24 (`v5`: node20); has a `python-path` output |

## Added in Block 2 (2026-10-10)
| Fact | Value | Source |
|---|---|---|
| How netaddr's CI runs its tests | `pip install -r requirements-dev.txt`, then `pip install .`, then `make ci` (`ruff format --check` and `pytest` with coverage). It runs on ubuntu-20.04, macos-latest and windows-latest, Python 3.8–3.12 plus PyPy | mirror: `.github/workflows/ci.yml`, `Makefile` at `master` |
| `pytest.ini` history | `3290b50` (2023-12-14) adds `--doctest-modules --doctest-glob="*.rst"`. Until `4024d7a944` (2024-02-08), `addopts` also carries `--cov-report …`, `--cov=netaddr` and `--cov-branch` | mirror: `git log -- pytest.ini`; `git show <base>:pytest.ini` |
| What that history means for tasks | t01 and all four dev bases need pytest-cov installed, or pytest stops with a usage error (exit 4) before running any test | local: the first validation run, pytest log |
| Test layout | 5 `__init__.py` files under `netaddr/tests/` (the tests are packages); no `conftest.py` anywhere | mirror |
| Data loading in older bases | 2020–2023 bases use stdlib `importlib.resources`, with `importlib_resources` only as a fallback, so Python 3.12 needs no extra package | mirror: `git grep` at the bases |
| Coverage files in netaddr's `.gitignore` | `coverage.xml`, `htmlcov/` and `netaddr/.coverage` are ignored, but **not** a `.coverage` at the repository root, where pytest-cov writes it | mirror: `.gitignore` at `8411226944` |
| coverage 6.5.0 (netaddr's pin) on Python 3.12 | No wheel for Python 3.12 (the oldest with one is 7.2.7), so 7.16.2 is used | local: `pip install --dry-run --only-binary=:all:` |
| `GIT_CONFIG_GLOBAL` pointing at a missing file or at `nul` | git reads no global config and reports no error. A real file is honoured, which proves the variable works. Test it outside any repository, because a repo-local setting overrides both | local: git 2.53.0.windows.3 |
| A full netaddr suite run on this laptop | about 3–4 s per run with pytest 7.4.4 (`--no-cov`), well under the 60 s limit | local: `validation.json` timings |

## Added in Block 3 (2026-10-10)
Docs: [CLI reference](https://code.claude.com/docs/en/cli-reference),
[model configuration](https://code.claude.com/docs/en/model-config).

| Fact | Value | Source |
|---|---|---|
| `--effort` values | `low`, `medium`, `high`, `xhigh`, `max`, and `ultracode` (`xhigh` with ultracode). Which levels are available depends on the model; a level the model doesn't support falls back to the highest supported level below it | docs: CLI reference, model configuration |
| Default effort | `high` on every model that supports effort, except `medium` for Opus 5.5, Sonnet 5.5 and Haiku 5.5, and `xhigh` for Opus 4.7 | docs: model configuration |
| Effort precedence | An explicit choice (`CLAUDE_CODE_EFFORT_LEVEL`, `--effort` or `/effort`) beats the settings, which beat the model default. A skill's or subagent's `effort` frontmatter overrides the session level, but not the environment variable | docs: model configuration |
| `--max-turns` | Limits agentic turns in print mode. There is no limit by default, and Claude Code exits with an error when the limit is reached | docs: CLI reference |
| Pinning a model | Aliases move to newer versions over time. Pin a version with the full model name, such as `claude-opus-5-5` | docs: model configuration |
| Claude Code version | Still 2.1.283 when these facts were checked | local: `claude --version` |
| ruff 0.17 and Markdown | `ruff format` also formats the Python code blocks inside Markdown files | local: `ruff format --check .` |

## Added in Block 4 (2026-10-10)
Observed with Claude Code 2.1.283 in the isolation smoke test, run `20261010-162539-6019e9`
([harness-smoke.md](harness-smoke.md)). Source: local, from the saved stream-json, hook and
network logs of that run.

| Fact | Value |
|---|---|
| The desktop app's shell | Exports about 30 Claude variables to the shells it starts, among them `CLAUDE_CODE_SIMPLE` (bare mode), `ANTHROPIC_BASE_URL`, session tokens and `CLAUDECODE`. A runner must not inherit them |
| Login with an allowlisted environment | `claude auth status` reports `loggedIn: true` and `authMethod: claude.ai` |
| A plain `claude -p` | Started in `default` (Manual) mode here, not `auto`. In `-p`, anything that needs approval is denied |
| `cat` outside the working directory | Blocked even without `blockReadsOutsideWorkingDirectories`: "Claude Code may only concatenate files from the allowed working directories" |
| `blockReadsOutsideWorkingDirectories` in dontAsk mode | Denies `python -c "…"` commands (`decision_reason_type: mode`), while `python -m pip --version` runs. Without it, all three tested inline forms run |
| `--restricted` | Confines Read and Write to the working directory ("--restricted confines the file tools to the working directory"). `--plugin-dir` plugins, their hooks and skills, `--mcp-config` servers and `--settings` hooks all still load. Only the built-in `agents-md` plugin remains |
| `--strict-mcp-config` | A plugin's own `.mcp.json` server doesn't appear in `mcp_servers`; servers passed with `--mcp-config` connect |
| dontAsk mode and MCP | An MCP tool without an allow rule is denied, even after ToolSearch loads it. `mcp__<server>` allows the server's tools |
| Hook command forms | Exec form doesn't expand `${VAR}` in `command` ("Executable not found in $PATH"). Shell form expands `$VAR` in Git Bash, and `${CLAUDE_PLUGIN_ROOT}` is substituted in both forms |
| Hook input `effort` | An object, such as `{"level": "medium"}`. In these runs only `PreToolUse` inputs carried it |
| `--tools` | `Agent` is accepted and appears as `Task` in the init event. `TaskCreate`, `TaskGet`, `TaskList`, `TaskUpdate` and `TaskStop` appear when named; `TaskOutput` didn't |
| The `system/init` event | Keys include `memory_paths` (auto memory's folder, absent with the recipe), `messaging_socket_path` (cross-session messaging), `powershell_path`, `skills`, `slash_commands`, `agents`, `plugins` and `mcp_servers` |
| claude.ai connectors in CLI sessions | From a plain terminal, a plain `claude -p` loads them: 5 connectors with 49 MCP tools in Tomer's rerun (`20261010-194746-a6dd4c`). Started from inside the desktop app, with the allowlisted environment, none loaded |
| Built-in plugins | `agents-md`, `telemetry` and `plugin-authoring` in a plain session (`path: "builtin"`) |
| `claude-haiku-5-5` | Accepted by the API, but Claude Code 2.1.283 logs `unrecognized_model` to stderr, so its cost estimate may use the wrong prices |

## Added in Phase 2 (2026-10-10)
| Fact | Value | Source |
|---|---|---|
| pip and upload dates | pip 25.0.1 in the venv has no option to filter packages by upload date. The two-week rule was applied with a dry-run resolve, a check of each version's PyPI upload date, and `requirements/dense-constraints.txt` | local: `pip install --help` |
| fastembed's bge-small | fastembed 0.8.1 maps `BAAI/bge-small-en-v1.5` to the Hugging Face repository `Qdrant/bge-small-en-v1.5-onnx-Q` (file `model_optimized.onnx`, 0.067 GB, 384 dimensions, input truncated at 512 tokens) | local: `fastembed/text/onnx_embedding.py` |
| That repository | "Quantized ONNX port of BAAI/bge-small-en-v1.5", MIT licence. The page doesn't say how it was quantized | Hugging Face: `Qdrant/bge-small-en-v1.5-onnx-Q` |
| The downloaded graph | Has no quantization operators: a byte search finds no `DynamicQuantizeLinear`, `MatMulInteger`, `QuantizeLinear`, `DequantizeLinear` or `QLinearMatMul`, and 252 `MatMul`. So activations aren't quantized per batch, and the batch size can change vectors only by float rounding. What "quantized" means here (perhaps half-precision weights) wasn't determined | local: `model_optimized.onnx` |
| fastembed's query path | For this model `query_embed` is the same as `embed`: no query instruction is added. Only multitask models override it | local: `fastembed/text/text_embedding_base.py` |
| BGE's query instruction | The English v1.5 models list "Represent this sentence for searching relevant passages:". The card suggests adding it to queries when searching for passages, recommends it for short queries, and says passages never get one. For v1.5, leaving it out "only has a slight degradation" | Hugging Face: `BAAI/bge-small-en-v1.5` model card |
| The separator after the instruction | Immaterial: the tokenizer (BertNormalizer, lowercasing, then BertPreTokenizer) splits on punctuation and whitespace. With and without the space after the colon, an instruction-plus-query string encodes to the same token IDs | local: the downloaded `tokenizer.json`, encoded with `tokenizers` 0.23.2 |
| The downloaded revision | `Qdrant/bge-small-en-v1.5-onnx-Q` at `aa8f8b060edb00e03bfdd08813a2949946c8ba55`: `model_optimized.onnx` is 63.4 MB. On Windows without Developer Mode, huggingface_hub copies files instead of symlinking them, and warns | local: `.work/models` after the first `rag-eval` |
| fastembed offline | `local_files_only=True`, or `HF_HUB_OFFLINE=1`, loads the model from `cache_dir` only and never downloads | local: `fastembed/common/model_management.py` |
| MCP protocol eras | The current revision is 2026-07-28 ("modern": the version travels in each request's `_meta`, and servers must implement `server/discover`). Revisions 2025-11-25 and earlier are "legacy" and start with an `initialize` handshake. A dual-era stdio client probes with `server/discover` and falls back to `initialize` on any error that isn't a recognized modern error | modelcontextprotocol.io: versioning, 2026-07-28 versioning and compatibility |
| Legacy version negotiation | "If the server supports the requested protocol version, it MUST respond with the same version. Otherwise, the server MUST respond with another protocol version it supports", which should be its latest. The client then sends `notifications/initialized` | modelcontextprotocol.io: 2025-11-25 lifecycle |
| Description limits | Claude Code truncates each MCP tool description and each server's instructions at 2,048 characters by default (`CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH`, from v2.1.280) | docs: MCP, tool search for server authors |
| Per-tool `alwaysLoad` | `"_meta": {"anthropic/alwaysLoad": true}` in a tool's `tools/list` entry loads that tool up front. "Startup doesn't wait for your server because of this value" | docs: MCP |
| Server-level `alwaysLoad` | `"alwaysLoad": true` in a server's configuration loads all its tools up front and makes startup wait for them, capped at the 5-second connect timeout | docs: MCP, exempt a server from deferral |
| MCP output size | A warning above 10,000 tokens and a limit of 25,000 tokens by default (`MAX_MCP_OUTPUT_TOKENS`). Text results over 50,000 characters are saved to a file unless the tool sets `_meta["anthropic/maxResultSizeChars"]` | docs: MCP |
| Input schemas | Top-level property names must be 1 to 64 characters from ASCII letters, digits, `_`, `.` and `-`, and the schema must be valid JSON Schema draft 2020-12. Claude Code excludes a tool that fails either check | docs: MCP |
| Skill frontmatter | `name`, `description`, `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context: fork`, `agent`, `background`, `hooks`, `paths`, `shell`. An unknown field is ignored without an error. `description` plus `when_to_use` is cut at 1,536 characters in the skill listing | docs: skills |
| `allowed-tools` in a skill | Grants those tools without asking during the turn that invokes the skill. It doesn't restrict the other tools, and workspace trust doesn't gate it | docs: skills |
| Plugin skill names | `/plugin-name:skill-name`. A frontmatter `name` replaces the folder name in the last segment | docs: skills |
| Subagent frontmatter | `name` (no `:`) and `description` are required. `tools` is a comma-separated string or list, and all tools are inherited if it's left out. `disallowedTools` removes tools. Both accept `mcp__<server>` for all of a server's tools. Leaving out `model` lets Claude Code pick through the subagent model order | docs: sub-agents |
| Plugin subagents | Ignore `hooks`, `mcpServers` and `permissionMode`. `agents/reviewer.md` in plugin `p` registers as `p:reviewer` | docs: sub-agents |
| Hook `timeout` | Seconds; the default for command hooks is 600 | docs: hooks |
| SessionStart output | Plain stdout is added to Claude's context, capped at 10,000 characters | docs: hooks |
| PreToolUse input | Common fields (`session_id`, `cwd`, `permission_mode`, `hook_event_name` and others) plus `tool_name`, `tool_input` (for Bash: `command`, `description`, `timeout`, `run_in_background`) and `tool_use_id` | docs: hooks |
| PreToolUse exits | 2 blocks the call and shows Claude the hook's stderr. Any other non-zero exit is a non-blocking error, and the call goes ahead | docs: hooks |
| The `if` field | Exactly one permission rule, evaluated only on tool events. For Bash it's best-effort: when Claude Code can't tell which commands an input runs, the hook runs anyway | docs: hooks |
| Hook environment | `CLAUDE_PROJECT_DIR`, `CLAUDE_PLUGIN_ROOT` and `CLAUDE_PLUGIN_DATA` are exported to command hooks | docs: hooks |
| Claude Code's MCP client (stdio) | 2.1.283 opened the kit server with `initialize`, asking for protocol version 2025-11-25, as client `claude-code` 2.1.283. It sent no `server/discover` probe first | local: kit smoke run `20261010-232255-e7e636`, the server's request log |
| `alwaysLoad` in practice | With `"alwaysLoad": true` on the server in `--mcp-config` and `_meta["anthropic/alwaysLoad"]` on each tool, Haiku called all four kit tools with no ToolSearch first. The run can't tell which of the two settings did it | local: the same run's transcript |
| Hook output in stream-json | Each hook run appears as `system` events `hook_started` and `hook_response`; the response carries `hook_event`, `stdout`, `stderr`, `exit_code` and `outcome` | local: Block 4 and kit smoke streams |
| A blocked commit in the transcript | The commit guard's exit 2 reaches Claude as the Bash tool's error result, which contains the hook's stderr; HEAD doesn't move | local: the kit smoke run |

## Added in Phase 3 (2026-10-11)
| Fact | Value | Source |
|---|---|---|
| `claude-haiku-5-5` on 2.1.283 | stderr logs `[claude-code:unrecognized_model] {"model":"claude-haiku-5-5",...}`. The result's `modelUsage` gives `costBasis: "unknown"` and `contextWindow: 200000`. For the kit smoke run, Claude Code estimated $0.29; at list prices, its token counts cost about $0.008 | local: kit smoke run `20261010-232255-e7e636` |
| Model IDs in the 2.1.283 binary | A byte search finds `claude-opus-5-5`, `claude-fable-5-1`, `claude-haiku-4-5` and the prefixes `claude-sonnet-5` and `claude-opus-5`, but neither `claude-haiku-5-5` nor `claude-sonnet-5-5`. It's a hint, not proof, of what 2.1.283 matches | local: the binary |
| IDs Claude Code can't resolve | The default output cap is 32,000 (with a cap of 128,000), and the session compacts at the context window Claude Code assumes for the ID | docs: env vars (`CLAUDE_CODE_MAX_OUTPUT_TOKENS`), model configuration |
| Effort support | Opus 5.5, Sonnet 5.5 and Haiku 5.5 take `low` to `max`. Models not listed, such as Haiku 4.5, don't support effort | docs: model configuration |
| Haiku 5.5 and Sonnet 5.5 | Both have a 1M-token context window, 128K max output and adaptive thinking. Their API default effort: `medium` for Haiku 5.5, `high` for Sonnet 5.5 | platform docs: models overview |
| List prices (per MTok: input / 5m cache write / 1h cache write / cache read / output) | Haiku 5.5 up to 100K-token prompts: $0.10 / $0.125 / $0.20 / $0.01 / $0.50. Over 100K: $0.50 / $0.625 / $1 / $0.05 / $2.50. Sonnet 5.5: $2 / $2.50 / $4 / $0.10 / $10. Opus 5.5: $4 / $5 / $8 / $0.20 / $20 | platform docs: pricing, read 2026-10-10 |
| Haiku 5.5's long-prompt tier | Each request is priced on its own. A request whose prompt is over 100,000 tokens pays the higher prices, and the prompt counts all input tokens, including cache reads and writes | platform docs: pricing, long context |
| Updates | Native installs update in the background. `DISABLE_AUTOUPDATER` stops only the background check: `claude update` and `claude install` still work. `DISABLE_UPDATES` blocks every update path. The installer takes an exact version | docs: setup |
| Update lock on the laptop | With `"env": {"DISABLE_UPDATES": "1"}` in Tomer's user settings (2026-10-11), `claude doctor` reports `Auto-updates: disabled (set by env: DISABLE_UPDATES)`, and the last update was to 2.1.283 on 2026-09-28. Installed versions: 2.1.222, 2.1.276 and 2.1.283 | local: `claude doctor` |
| Releases after 2.1.283 | 2.1.296 is the newest. 2.1.293 added Haiku 5.5 and its prices. 2.1.292 made stdio MCP servers negotiate 2026-07-28 by default. 2.1.290 stopped `--restricted` sessions opening the cross-session messaging socket. 2.1.295 made `--tools` and `--restricted` apply to built-in tools that register after launch. 2.1.296 fixed token counts on Haiku 5.5 and raised the up-front MCP description limit to 4,096 | the Claude Code changelog |
| MCP client runtime v2 | It asks stdio servers whether they support the newer revision, and connects to the others as v1 does. `MCP_PROTOCOL_NEGOTIATION=legacy` keeps every server on the earlier handshake | docs: MCP, client runtimes |
| Non-Claude models | Anthropic "doesn't support routing Claude Code to non-Claude models through any gateway" | docs: LLM gateways |
| Effort on 2.1.283 with Haiku 5.5 | The init event says `per_turn_effort_active: true`, and hook inputs carry `effort: {"level": "medium"}`. What each request carried can't be seen in the transcript | local: the kit smoke run |
| Usage in stream-json `assistant` events | It's the snapshot from when each message started: the input side (input, cache reads, cache writes with their 5m/1h split) is final, but the output count isn't. The kit smoke run's three messages add up to 19 output tokens there, against 1,658 in the result event | local: kit smoke run `20261010-232255-e7e636` |
| One message, several events | Each content block arrives as its own `assistant` event, and they share the message id and the usage. 9 events carried 3 API requests | local: the same run; docs: Agent SDK streaming output |
| `--include-partial-messages` | Exists in 2.1.283 ("Include partial message chunks as they arrive"). It adds `stream_event` messages that wrap the raw API events (`message_start`, `content_block_delta`, `message_delta`, `message_stop`). They come for the main session only: subagents' token deltas aren't forwarded | local: `claude --help`; docs: Agent SDK streaming output |
| `message_delta` usage | The counts in `message_delta`'s `usage` are cumulative, so a message's last `message_delta` holds its final output count | platform docs: streaming messages |
| User events in `-p` stream-json | The prompt isn't echoed, and tool results arrive as user events. Invoking a skill adds one synthetic user message (`isSynthetic: true`) whose text starts with `Base directory for this skill: <path>` and continues with the skill's body. (An earlier version of this row said a skill added nothing; that session never invoked a skill.) | local: Block 4 and kit smoke streams; pilot run `pilot-haiku/netaddr-d01/kit` |

## Added on 2026-10-11 (the test runs)
| Fact | Value | Source |
|---|---|---|
| The plugin's own `.mcp.json` route on 2.1.283 | With `--plugin-dir plugin`, `--restricted` and no `--strict-mcp-config`, the init event lists the server as `plugin:repopilot:repo-knowledge` (`source: plugin`, `connected`). Its tools are `mcp__plugin_repopilot_repo-knowledge__<tool>`, and the allow rule `mcp__plugin_repopilot_repo-knowledge` covers them. `alwaysLoad` held: the first kit tool needed no ToolSearch. `${REPOPILOT_PYTHON:-python3}` was expanded with `REPOPILOT_PYTHON` set. No other MCP server loaded | local: kit smoke `20261011-150016-f1ae4a` (`--route plugin`) |
| A stdio plugin server's environment and root | The server inherited the session's environment: it wrote its request log to `REPOPILOT_MCP_LOG`. With no `--root`, it served the workspace, and its `search` answers cite `netaddr/` paths | local: the same run |
| `python3` on this laptop | Only `WindowsApps\python3.exe`, the Microsoft Store alias. No Store Python package is installed, and the Python 3.12 install has no `python3.exe`. So the kit's `${REPOPILOT_PYTHON:-python3}` fallback can't start the server or the hooks here | local: `Get-Command`, `Get-AppxPackage`, the install folder (2026-10-11) |
| `claude plugin eval` on native Windows (2.1.283) | It ran a case end to end, exit 0, in 42 s: a with-arm and a without-arm with 1 run each, the real plugin server (`--mocks off`, `--allow-tools "mcp__plugin_repopilot_repo-knowledge__*"`), and `--judge-model claude-haiku-5-5`, which was accepted. Its `costUsd`, an estimate, was $0.50 | local: Q&A smoke `20261011-152153-b5e531` |
| A Bash `scaffold_script` on native Windows | With `--scaffold`, Git Bash first on PATH and `CLAUDE_CODE_GIT_BASH_PATH` set, the scaffold cloned the local mirror into each run's empty workspace. Which bash ran it isn't logged. It was probably Git Bash: a `C:/…` path and Windows git wouldn't work under WSL's launcher | local: the same run |
| `aggregate-result.json` (schemaVersion 1) as written | Top level: `schemaVersion`, `claudeVersion`, `startedAt`, `durationSeconds`, `costUsd`, `partial`, `suite`, `cases`, `aggregates`. A case: `name`, `dir`, `source`, `promptMarkdown`, `runsPerCase`, `timeoutSeconds`, `maxTurns`, `graders`, `arms` (`with`, `without`), `aggregates`. A run: `score`, `passed`, `turns`, `costUsd`, `judgeCostUsd`, `durationSeconds`, `startedAt`, `error`, `tracePath` (a temp folder), `skippedPaidGraders`, `graders`. A grader result: `name`, `passed`, `weight`, `explanation`, `withOnly`, `scored`, `judgeVotes`, `evidence` | local: the same run |
| A run's environment under `plugin eval` | Only an allowlist (PATH and locale, proxy and certificates, the provider's variables, most `ANTHROPIC_*` and `CLAUDE_CODE_*` settings) and `EVAL_*` variables reach a run. A case's `env` takes only `EVAL_*` keys. So `REPOPILOT_PYTHON` doesn't reach the plugin's server or hooks. Not tested: the smoke test named the Python directly | docs: plugin evals ("How runs are isolated", "prompt.md frontmatter"), read 2026-10-11 |
| `--trust-plugin` | No entry naming the staged plugin's path appeared in `~/.claude.json`. Whether it touched the repository's existing entry wasn't determined | local: after the same run |
| The kit's BM25 path on the dev laptop | At the golden commit (1,759 chunks), the median of 5 builds is 0.83 s to build the index and 0.85 s for BM25's statistics, so 1.6 s to a searchable engine (the first, cold build took 3.3 s). A query (k = 10) takes 1.8 ms at the median and 3.6 ms at the 95th percentile, over 125 queries. These replace the earlier "builds in seconds" | local: `rag-bench`, `eval/rag/results/bm25-benchmark.json` (2026-10-11) |
| Per-request token sums vs Claude Code's totals, on 2.1.283 with Haiku 5.5 | In all 26 runs, the runner's sums of the per-request counts equal the result event's `modelUsage` totals: input, output, cache reads and cache writes. That's the 8 `pilot-haiku` runs and the 18 `test-haiku` runs, with no subagent requests. Whatever 2.1.296 fixed in Haiku 5.5's token counts, it didn't show as a mismatch here. Both sides come from the same client, so this shows they're consistent, not that they match the API's billing | local: `eval/runs/pilot-haiku`, `eval/runs/test-haiku`, each run's `metrics.json` |

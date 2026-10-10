"""PreToolUse hook for Bash: checks a `git commit` before it runs.

It blocks the commit (exit 2, with the reason on stderr for Claude) when:
- a line being committed looks like a secret: a key, a token or a hard-coded credential;
- the tests related to the changed Python files fail, or don't finish in time;
- the guard itself fails. It fails closed.

The secret scan needs only the standard library. Finding the related tests needs the repopilot
package; without it the tests are skipped. The tests run with the `python` on PATH, the
project's own environment, not the interpreter running this hook.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT_S = int(os.environ.get("REPOPILOT_GUARD_TIMEOUT", "120"))
PREFIX = "repopilot commit guard"

SECRETS = (
    ("an AWS access key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_\w{22,})\b")),
    ("a private key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("a Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("an API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}")),
)
CREDENTIAL = re.compile(
    r"(?i)[\w-]*(?:password|passwd|secret|api_?key|access_?key|auth_?token|token)[\"']?"
    r"\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']"
)
PLACEHOLDER = re.compile(
    r"(?i)example|dummy|changeme|placeholder|your|xxx|\*\*\*|fake|test|sample|redacted|<|\$\{|\{\{"
)
VALUE_OPTIONS = {  # git commit options that take the next word as their value
    "-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date", "--template",
    "--reuse-message", "--reedit-message", "--fixup", "--squash", "--cleanup", "--trailer",
    "--pathspec-from-file",
}  # fmt: skip
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}


class Blocked(Exception):
    """The commit must not run; the message says why."""


def git(root: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=root,
        capture_output=True,
        env=env,
        timeout=60,
    )
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {error}")
    return result.stdout.decode("utf-8", "replace")


def git_commands(command: str):
    """(git's -C directory or None, subcommand, its arguments) for each git call in a command."""
    for part in re.split(r"&&|\|\||[;|&\n]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        while words and re.match(r"^\w+=", words[0]):  # VAR=value prefixes
            words = words[1:]
        if not words or Path(words[0]).name.lower() not in ("git", "git.exe"):
            continue
        rest, directory = words[1:], None
        while rest and rest[0].startswith("-"):
            option = rest.pop(0)
            if option in GIT_VALUE_OPTIONS and rest:
                value = rest.pop(0)
                if option == "-C":
                    directory = value
        if rest:
            yield directory, rest[0], rest[1:]


def commit_scope(args: list[str]) -> bool:
    """Whether a commit with these arguments also takes unstaged changes (-a or paths)."""
    rest = list(args)
    while rest:
        word = rest.pop(0)
        if word == "--":
            return True
        if word in VALUE_OPTIONS:
            if rest:
                rest.pop(0)
        elif word in ("-a", "--all") or re.match(r"^-[a-zA-Z]*a[a-zA-Z]*$", word):
            return True
        elif not word.startswith("-"):
            return True  # a pathspec
    return False


def added_lines(diff: str):
    """(path, line number, text) for every line a unified diff adds."""
    path, number = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
            number = int(match.group(1)) if match else 0
        elif line.startswith("+") and path:
            yield path, number, line[1:]
            number += 1
        elif line.startswith(" "):
            number += 1


def untracked_lines(root: Path):
    for path in git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0"):
        file = root / path
        if not path or not file.is_file() or file.stat().st_size > 1_000_000:
            continue
        text = file.read_bytes().decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), 1):
            yield path, number, line


def find_secrets(lines) -> list[str]:
    found = []
    for path, number, text in lines:
        for kind, pattern in SECRETS:
            if pattern.search(text):
                found.append(f"{path}:{number}: {kind}")
        match = CREDENTIAL.search(text)
        if match and not PLACEHOLDER.search(match.group(1)):
            found.append(f"{path}:{number}: a hard-coded credential")
    return found


def run_related_tests(root: Path, paths: list[str]) -> None:
    try:
        from repopilot.conventions import doctest_modules
        from repopilot.related import find_related, pytest_args
    except ImportError:
        print(f"{PREFIX}: the repopilot package is missing; tests skipped", file=sys.stderr)
        return
    doctests_on = doctest_modules(root)
    args: list[str] = []
    for path in paths:
        related = find_related(root, path)
        args += [arg for arg in pytest_args(related, doctests_on) if arg not in args]
    if not args:
        return
    python = shutil.which("python") or shutil.which("python3") or sys.executable
    command = [python, "-m", "pytest", "-q", *args]
    try:
        result = subprocess.run(
            command, cwd=root, capture_output=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired as exc:
        raise Blocked(
            f"the related tests didn't finish within {TIMEOUT_S} s: {' '.join(args)}"
        ) from exc
    if result.returncode not in (0, 5):  # 5: pytest collected no tests
        output = result.stdout.decode("utf-8", "replace").strip().splitlines()
        tail = "\n".join(output[-15:])
        raise Blocked(
            f"related tests failed. Fix them before committing.\n"
            f"python -m pytest {' '.join(args)}\n{tail}"
        )


def check(command: str, cwd: Path) -> None:
    calls = list(git_commands(command))
    commits = [(d, args) for d, sub, args in calls if sub == "commit"]
    if not commits:
        return
    adds_first = any(sub == "add" for _, sub, _ in calls)
    for directory, args in commits:
        root = Path(git(cwd / (directory or "."), "rev-parse", "--show-toplevel").strip())
        wider = adds_first or commit_scope(args)
        diff = git(root, "diff", "--cached", "--no-color", "--no-ext-diff", "-U0")
        names = git(root, "diff", "--cached", "--name-only", "-z").split("\0")
        lines = list(added_lines(diff))
        if wider:
            lines += added_lines(git(root, "diff", "--no-color", "--no-ext-diff", "-U0"))
            names += git(root, "diff", "--name-only", "-z").split("\0")
        if adds_first:
            lines += untracked_lines(root)
            names += git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
        secrets = find_secrets(lines)
        if secrets:
            listed = "\n".join(f"- {s}" for s in secrets[:20])
            raise Blocked(
                "this commit would add what looks like a secret. Remove it from the changes "
                "(use an environment variable or a config file that isn't committed), "
                f"then commit again.\n{listed}"
            )
        python_files = sorted({n for n in names if n.endswith(".py") and (root / n).is_file()})
        run_related_tests(root, python_files)


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        if data.get("tool_name") != "Bash":
            return 0
        command = (data.get("tool_input") or {}).get("command") or ""
        check(command, Path(data.get("cwd") or os.getcwd()))
        return 0
    except Blocked as exc:
        print(f"{PREFIX}: blocked: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # fail closed
        print(f"{PREFIX}: blocked, because the guard failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

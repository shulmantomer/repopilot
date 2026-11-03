"""Split a real fix commit into hidden tests, the gold patch and ignored files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from repopilot_eval.gitenv import git, git_text

DIFF_OPTIONS = [
    "--binary",
    "--full-index",
    "--no-renames",
    "--no-color",
    "--no-ext-diff",
    "--src-prefix=a/",
    "--dst-prefix=b/",
]


@dataclass(frozen=True)
class RepoSpec:
    """What the eval needs to know about a target repository."""

    name: str
    url: str
    test_prefixes: tuple[str, ...]
    source_prefixes: tuple[str, ...]
    probe_module: str
    protected_patterns: tuple[str, ...] = ("pytest.ini", "tox.ini", "conftest.py", "*/conftest.py")
    # Extra arguments for every graded test run, after the project's own pytest configuration.
    pytest_args: tuple[str, ...] = ()
    # "suite" runs the whole test suite; "hidden_files" runs only the task's hidden test files,
    # for repositories whose full suite is too slow to run 6 times per task (eval v2).
    test_scope: Literal["suite", "hidden_files"] = "suite"
    timeout_s: float = 60.0
    requirements: str = ""  # the grader's and agent's pins; "": eval/envs/<name>-requirements.txt
    agent_venv: str = ".venv-agent"
    workspace_package: str = ""  # the kit smoke test's citation check; "" means "<probe_module>/"
    patch_excludes: tuple[str, ...] = (".coverage",)  # PROTOCOL v1, section 6, step 3

    @property
    def requirements_path(self) -> str:
        return self.requirements or f"eval/envs/{self.name}-requirements.txt"

    @property
    def package_prefix(self) -> str:
        return self.workspace_package or f"{self.probe_module}/"

    def test_paths(self, hidden_test_files: list[str]) -> tuple[str, ...]:
        """The pytest path arguments of a graded run: none (the whole suite) or the hidden files."""
        return tuple(hidden_test_files) if self.test_scope == "hidden_files" else ()


NETADDR = RepoSpec(
    name="netaddr",
    url="https://github.com/netaddr/netaddr",
    test_prefixes=("netaddr/tests/",),
    source_prefixes=("netaddr/",),
    probe_module="netaddr",
    # Older commits put --cov options in pytest.ini; keep them valid but switch coverage off.
    pytest_args=("--no-cov",),
)


def classify(path: str, spec: RepoSpec) -> Literal["test", "source", "ignored"]:
    if path.startswith(spec.test_prefixes):
        return "test"
    if path.startswith(spec.source_prefixes):
        return "source"
    return "ignored"


@dataclass(frozen=True)
class FixSplit:
    base_sha: str
    fix_sha: str
    test_files: list[str]
    source_files: list[str]
    ignored_files: list[str]
    test_patch: bytes
    gold_patch: bytes
    deletes_only_tests: bool


def diff_paths(repo: Path, old: str, new: str, paths: list[str]) -> bytes:
    """A byte-exact patch from ``old`` to ``new`` limited to ``paths`` (empty when no paths)."""
    if not paths:
        return b""
    return git(["diff", *DIFF_OPTIONS, old, new, "--", *paths], cwd=repo)


def split_fix(mirror: Path, fix_sha: str, spec: RepoSpec) -> FixSplit:
    fix = git_text(["rev-parse", "--verify", f"{fix_sha}^{{commit}}"], cwd=mirror).strip()
    parents = git_text(["rev-list", "--parents", "-n", "1", fix], cwd=mirror).split()[1:]
    if len(parents) != 1:
        raise ValueError(f"{fix} has {len(parents)} parents; a task needs exactly one parent")
    base = parents[0]

    changed = git(["diff", "--name-only", "--no-renames", "-z", base, fix], cwd=mirror)
    paths = sorted(name for name in changed.decode("utf-8").split("\0") if name)
    groups: dict[str, list[str]] = {"test": [], "source": [], "ignored": []}
    for path in paths:
        groups[classify(path, spec)].append(path)

    added = 0
    deleted = 0
    if groups["test"]:
        numstat = git_text(
            ["diff", "--numstat", "--no-renames", base, fix, "--", *groups["test"]], cwd=mirror
        )
        for line in numstat.splitlines():
            plus, minus, _ = line.split("\t", 2)
            added += int(plus) if plus != "-" else 0
            deleted += int(minus) if minus != "-" else 0

    return FixSplit(
        base_sha=base,
        fix_sha=fix,
        test_files=groups["test"],
        source_files=groups["source"],
        ignored_files=groups["ignored"],
        test_patch=diff_paths(mirror, base, fix, groups["test"]),
        gold_patch=diff_paths(mirror, base, fix, groups["source"]),
        deletes_only_tests=bool(groups["test"]) and added == 0 and deleted > 0,
    )

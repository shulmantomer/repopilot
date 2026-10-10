"""Leak check for issue texts: does an issue give away the real fix?

The lint compares an issue text with the task's own solution material: the base and fixed
versions of every source file the fix changes, the fix and hidden-test patches, the commit
SHAs and the fix's commit subject.

- **error** (never waived): commit SHAs, GitHub references, code copied from the real fix,
  the fix's commit subject.
- **warning** (fix it, or acknowledge it in task.yaml with a reason Tomer approves):
  internal identifiers the fix adds or removes, string literals the fix adds, references to
  the files involved, hidden test names and copied hidden-test lines.
- **info** (listed for the reviewer only): plain lowercase words the fix adds or removes.

It is a heuristic that supports a human review; it does not replace one.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import io
import keyword
import re
import tokenize
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.gitenv import git_text, read_blobs
from repopilot_eval.task import GOLD_PATCH, TEST_PATCH, Task

MIN_COPIED_CHARS = 20
MIN_LITERAL_CHARS = 8

ALWAYS_ALLOWED = (
    frozenset(dir(builtins))
    | frozenset(keyword.kwlist)
    | frozenset(keyword.softkwlist)
    | {"self", "cls"}
)
HEX_RUN = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{7,40}(?![0-9A-Fa-f])")
GITHUB_REFERENCES = (
    re.compile(r"(?<![\w&])#\d+\b"),
    re.compile(r"\b(?:issues?|prs?|pull requests?)\s*#?\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bgh-\d+\b", re.IGNORECASE),
    re.compile(r"github\.com/[\w.-]+", re.IGNORECASE),
)
LEADING_KEYWORD = re.compile(
    r"^(?:return|if|elif|while|raise|assert|else|for|with|yield|await|not)\b\s*"
)
ASSIGNMENT = re.compile(r"^[\w.\[\]'\"]+\s*[-+*/%|&^]?=\s*(?P<rhs>.+)$")
FSTRING_MIDDLE = getattr(tokenize, "FSTRING_MIDDLE", None)


@dataclass(frozen=True)
class Finding:
    severity: str  # "error", "warning" or "info"
    kind: str
    token: str
    detail: str

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.token}"


@dataclass(frozen=True)
class SolutionMaterial:
    base_sha: str
    fix_sha: str
    fix_subject: str
    gold_patch: str
    test_patch: str
    changed_sources: tuple[tuple[str, str, str], ...]  # (path, base text, fixed text)
    public_names: frozenset[str]
    gold_files: tuple[str, ...]
    hidden_files: tuple[str, ...]
    package: str = ""


# --- public API ------------------------------------------------------------------------------


def _parse(source: str) -> ast.Module | None:
    # Old netaddr sources contain invalid escapes ('\*') that Python 3.12 warns about.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            return ast.parse(source)
        except SyntaxError:
            return None


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    args = function.args
    names = [a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]]
    names += [a.arg for a in (args.vararg, args.kwarg) if a is not None]
    return {name for name in names if name not in ("self", "cls")}


def _members(node: ast.AST) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return _parameters(node)
    names: set[str] = set()
    for item in getattr(node, "body", []):
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not item.name.startswith("_"):
                names.add(item.name)
                names |= _parameters(item)
            elif item.name == "__init__":
                names |= _parameters(item)
    return names


def public_api(sources: Mapping[str, str], package: str) -> frozenset[str]:
    """Names a user of ``package`` can see: its exports and their methods and parameters.

    Exports come from ``__all__`` in ``<package>/__init__.py`` when it exists (netaddr since
    2024), otherwise from the names that file imports or defines (older netaddr).
    """
    tree = _parse(sources.get(f"{package}/__init__.py", "")) or ast.Module(body=[], type_ignores=[])
    dunder_all: set[str] | None = None
    implicit: set[str] = set()
    originals: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if "__all__" in targets and isinstance(node.value, (ast.List, ast.Tuple)):
                dunder_all = {
                    e.value
                    for e in node.value.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)
                }
            implicit |= targets
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    originals.add(alias.name)
                    implicit.add(alias.asname or alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            implicit.add(node.name)
    exported = dunder_all if dunder_all is not None else implicit
    exported = {name for name in exported if not name.startswith("_")}

    wanted = exported | originals
    members: set[str] = set()
    for text in sources.values():
        module = _parse(text)
        for node in module.body if module else []:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name in wanted
            ):
                members |= _members(node)
    return frozenset(name for name in exported | members if not name.startswith("_"))


# --- solution tokens -------------------------------------------------------------------------


def _docstring_starts(source: str) -> set[tuple[int, int]]:
    tree = _parse(source)
    starts = set()
    for node in ast.walk(tree) if tree else []:
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                if isinstance(body[0].value.value, str):
                    starts.add((body[0].value.lineno, body[0].value.col_offset))
    return starts


def _code_tokens(source: str) -> list[tuple[int, str, str]]:
    """(row, kind, text) for names and string-literal values; comments and docstrings skipped."""
    if not source:
        return []
    docstrings = _docstring_starts(source)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    found = []
    for token in tokens:
        row = token.start[0]
        if token.type == tokenize.NAME:
            found.append((row, "name", token.string))
        elif token.type == tokenize.STRING and token.start not in docstrings:
            try:
                value = ast.literal_eval(token.string)
            except (ValueError, SyntaxError):
                continue
            if isinstance(value, str) and value:
                found.append((row, "literal", value))
        elif FSTRING_MIDDLE is not None and token.type == FSTRING_MIDDLE:
            found.append((row, "literal", token.string))
    return found


def _changed_rows(base: str, fixed: str) -> tuple[set[int], set[int]]:
    """1-based line numbers the fix removes or replaces (base) and adds or replaces (fixed)."""
    matcher = difflib.SequenceMatcher(a=base.splitlines(), b=fixed.splitlines(), autojunk=False)
    removed: set[int] = set()
    added: set[int] = set()
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed |= set(range(i1 + 1, i2 + 1))
        if tag in ("replace", "insert"):
            added |= set(range(j1 + 1, j2 + 1))
    return removed, added


def solution_tokens(base: str, fixed: str) -> tuple[set[str], set[str]]:
    """Names on the code lines the fix changes, and string literals the fix introduces.

    Literals on removed lines are symptoms a user may quote, so only literals that are new
    (absent from the base file) count.
    """
    removed_rows, added_rows = _changed_rows(base, fixed)
    base_tokens = _code_tokens(base)
    fixed_tokens = _code_tokens(fixed)
    names = {text for row, kind, text in base_tokens if kind == "name" and row in removed_rows}
    names |= {text for row, kind, text in fixed_tokens if kind == "name" and row in added_rows}
    base_literals = {text for _row, kind, text in base_tokens if kind == "literal"}
    literals = {
        text
        for row, kind, text in fixed_tokens
        if kind == "literal" and row in added_rows and text not in base_literals
    }
    return names, literals


# --- the lint --------------------------------------------------------------------------------


def _flatten(text: str) -> str:
    return " ".join(text.split())


def _changed_lines(patch: str, signs: str = "+-") -> list[str]:
    lines = []
    for line in patch.replace("\r\n", "\n").split("\n"):
        if line[:1] in signs and not line.startswith(("+++", "---")):
            stripped = line[1:].strip()
            if stripped:
                lines.append(stripped)
    return lines


def _copy_candidates(lines: Iterable[str]) -> tuple[set[str], set[str]]:
    """Copyable fragments of ``lines``: (statements, assignment values).

    Statements are each line, also without a doctest prompt or a leading keyword. Values are
    the right-hand side of an assignment on its own, which can coincide with what a user sees
    (the IPv6 loopback network itself, for example), so copying one is only a warning.
    """
    statements: set[str] = set()
    values: set[str] = set()
    for line in lines:
        flat = _flatten(line)
        unprompted = re.sub(r"^(?:>>>|\.\.\.)\s*", "", flat)
        without_keyword = LEADING_KEYWORD.sub("", unprompted).rstrip(":").strip()
        statements |= {v for v in (flat, unprompted, without_keyword) if len(v) >= MIN_COPIED_CHARS}
        assignment = ASSIGNMENT.match(without_keyword)
        if assignment and len(assignment.group("rhs").strip()) >= MIN_COPIED_CHARS:
            values.add(assignment.group("rhs").strip())
    return statements, values - statements


def _distinctive(name: str) -> bool:
    core = name.strip("_")
    return len(name) >= 3 and ("_" in core or any(c.isdigit() or c.isupper() for c in name))


def _contains_word(text: str, word: str, *, ignore_case: bool = False) -> bool:
    pattern = rf"(?<![\w]){re.escape(word)}(?![\w])"
    return re.search(pattern, text, re.IGNORECASE if ignore_case else 0) is not None


def _subject_core(subject: str) -> str:
    core = re.sub(r"\s*\(#\d+\)\s*$", "", subject.strip()).strip().rstrip(".").lower()
    return _flatten(core)


def _dotted(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def lint_issue(text: str, material: SolutionMaterial) -> list[Finding]:
    findings: dict[str, Finding] = {}

    def add(severity: str, kind: str, token: str, detail: str) -> None:
        finding = Finding(severity, kind, token, detail)
        findings.setdefault(finding.key, finding)

    flat = _flatten(text)

    # Errors.
    for match in HEX_RUN.finditer(text):
        token = match.group(0).lower()
        if material.base_sha.startswith(token) or material.fix_sha.startswith(token):
            add("error", "commit-sha", token, "a commit SHA of this task")
    for pattern in GITHUB_REFERENCES:
        for match in pattern.finditer(text):
            add("error", "github-reference", match.group(0), "points at the original issue or PR")
    fix_statements, fix_values = _copy_candidates(_changed_lines(material.gold_patch))
    for candidate in sorted(fix_statements):
        if candidate in flat:
            add("error", "fix-code", candidate[:60], "code copied from the real fix")
    for candidate in sorted(fix_values):
        if candidate in flat:
            add("warning", "fix-expression", candidate[:60], "a value the real fix assigns")
    subject = _subject_core(material.fix_subject)
    if len(subject) >= 15 and subject in flat.lower():
        add("error", "fix-subject", subject, "the fix's commit subject")

    # Warnings and info: tokens of the fix.
    names: set[str] = set()
    literals: set[str] = set()
    for _path, base, fixed in material.changed_sources:
        changed_names, new_literals = solution_tokens(base, fixed)
        names |= changed_names
        literals |= new_literals
    for name in sorted(names - material.public_names - ALWAYS_ALLOWED):
        if _distinctive(name):
            if _contains_word(text, name):
                add("warning", "solution-identifier", name, "an internal name the fix changes")
        elif len(name) >= 4 and _contains_word(text, name, ignore_case=True):
            add("info", "solution-word", name, "a word the fix's code uses")
    for literal in sorted(literals):
        core = literal.strip()
        if len(core) >= MIN_LITERAL_CHARS and core.lower() in text.lower():
            add("warning", "new-literal", core, "a string the fix introduces")

    # Warnings: files, hidden test names and lines.
    for path in (*material.gold_files, *material.hidden_files):
        for reference in (path, path.replace("/", "\\")):
            if reference in text:
                add("warning", "file-reference", path, "names a file the fix or hidden tests touch")
        basename = PurePosixPath(path).name
        if re.search(rf"(?<![\w/\\.]){re.escape(basename)}(?![\w])", text):
            add("warning", "file-reference", basename, "names a file the fix or hidden tests touch")
        dotted = _dotted(path)
        if dotted and dotted != material.package and _contains_word(text, dotted):
            add("warning", "file-reference", dotted, "names a module the fix or hidden tests touch")
    added_test_lines = _changed_lines(material.test_patch, signs="+")
    for line in added_test_lines:
        match = re.match(r"(?:async\s+)?def\s+(test_\w+)", line)
        if match and _contains_word(text, match.group(1)):
            add("warning", "hidden-test-name", match.group(1), "names a hidden test")
    test_statements, test_values = _copy_candidates(added_test_lines)
    for candidate in sorted(test_statements | test_values):
        if candidate in flat:
            add("warning", "hidden-test-line", candidate[:60], "copies a hidden test line")

    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(findings.values(), key=lambda f: (order[f.severity], f.kind, f.token))


def blocking(findings: Iterable[Finding], acknowledged: Iterable[str]) -> list[Finding]:
    """Findings that stop a freeze: every error, and warnings nobody acknowledged."""
    acknowledged = set(acknowledged)
    return [
        f
        for f in findings
        if f.severity == "error" or (f.severity == "warning" and f.key not in acknowledged)
    ]


# --- loading a task's solution material ------------------------------------------------------


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")


def load_material(task: Task, task_dir: Path, mirror: Path, spec: RepoSpec) -> SolutionMaterial:
    listing = git_text(
        ["ls-tree", "-r", "--name-only", task.base_sha, "--", f"{spec.probe_module}/"], cwd=mirror
    ).splitlines()
    package_files = [
        p for p in listing if p.endswith(".py") and not p.startswith(spec.test_prefixes)
    ]
    python_sources = [p for p in task.source_files if p.endswith(".py")]
    specs = sorted(
        {f"{task.base_sha}:{p}" for p in package_files + python_sources}
        | {f"{task.fix_sha}:{p}" for p in python_sources}
    )
    blobs = read_blobs(mirror, specs)

    def text(rev: str, path: str) -> str:
        return (blobs.get(f"{rev}:{path}") or b"").decode("utf-8", errors="replace")

    return SolutionMaterial(
        base_sha=task.base_sha,
        fix_sha=task.fix_sha,
        fix_subject=task.fix_subject,
        gold_patch=_read_text(task_dir / GOLD_PATCH),
        test_patch=_read_text(task_dir / TEST_PATCH),
        changed_sources=tuple(
            (p, text(task.base_sha, p), text(task.fix_sha, p)) for p in python_sources
        ),
        public_names=public_api(
            {p: text(task.base_sha, p) for p in package_files}, spec.probe_module
        ),
        gold_files=tuple(task.source_files),
        hidden_files=tuple(task.test_files),
        package=spec.probe_module,
    )

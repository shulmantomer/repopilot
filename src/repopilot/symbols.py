"""Python definitions and references for the live tools, read from the working tree.

The live tools read files when they're called, not from the index, so their answers follow
Claude's edits. Each Python file is reduced in one pass to its facts: its definitions, the
lines where each name is used, and its tests with the names they use. Facts are cached by the
file's modification time and size, and ``python -m repopilot index`` saves them for every file,
so a server only parses the files that changed since. A file is opened at all only when the
name asked for appears in its text: a file that never spells a name can't define or use it.
"""

from __future__ import annotations

import ast
import hashlib
import json
import warnings
from collections.abc import Iterator
from dataclasses import astuple, dataclass, field
from pathlib import Path

from repopilot.index.files import MAX_BYTES, classify, listed_paths, readable

MAX_REFERENCES = 50
FACTS_DIR = "facts"
FACTS_FORMAT = 1
_BLOCKS = (ast.If, ast.Try, ast.With)  # module- and class-level blocks that can hold definitions

Key = tuple[int, int]  # (st_mtime_ns, st_size)

_listing: dict[Path, tuple[Key, bool]] = {}
_texts: dict[Path, tuple[Key, str]] = {}
_facts: dict[Path, tuple[Key, FileFacts]] = {}
_saved: Path | None = None
_saved_keys: dict[str, Key] = {}  # files that passed python_files' checks when saved
LISTING_FILE = "listing.json"


def clear_caches() -> None:
    global _saved
    _listing.clear()
    _texts.clear()
    _facts.clear()
    _saved_keys.clear()
    _saved = None


def use_saved_facts(index_dir: Path) -> None:
    """Read facts saved by ``save_facts`` in ``index_dir`` while their files are unchanged."""
    global _saved
    directory = Path(index_dir) / FACTS_DIR
    _saved = directory if directory.is_dir() else None
    _saved_keys.clear()
    listing_file = directory / LISTING_FILE
    if _saved is not None and listing_file.exists():
        saved = json.loads(listing_file.read_text(encoding="utf-8"))
        _saved_keys.update({path: tuple(key) for path, key in saved.items()})


def _key(file: Path) -> Key | None:
    try:
        stat = file.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def python_files(root: Path) -> list[tuple[str, str]]:
    """(path, kind) of the repository's Python files, tracked or new, for the live tools.

    The same files as ``select_files(root, untracked=True)`` restricted to Python code and
    tests, with each file's checks cached by its stat.
    """
    return [(path, kind) for path, kind, _ in listing(root)]


def listing(root: Path) -> list[tuple[str, str, Key]]:
    """``python_files`` with each file's stat key, taken once, for the rest of the call."""
    found = []
    for path in listed_paths(root, untracked=True):
        kind = classify(path)
        if kind not in ("code", "test") or not path.endswith(".py"):
            continue
        file = root / path
        key = _key(file)
        if key is None:
            continue
        cached = _listing.get(file)
        if cached is None or cached[0] != key:
            # A file unchanged since the index was saved passed these checks then.
            ok = _saved_keys.get(path) == key or readable(root, path, MAX_BYTES)
            cached = (key, ok)
            _listing[file] = cached
        if cached[1]:
            found.append((path, kind, key))
    return found


def text_of(file: Path, key: Key | None = None) -> str:
    key = key or _key(file)
    cached = _texts.get(file)
    if cached is None or cached[0] != key:
        cached = (key, file.read_bytes().decode("utf-8", errors="replace"))
        _texts[file] = cached
    return cached[1]


def parse(file: Path) -> tuple[ast.Module | None, list[str]]:
    """The file's syntax tree (None if it doesn't parse) and its lines."""
    source = file.read_bytes().decode("utf-8", errors="replace")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # old sources can have invalid escapes
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        tree = None
    return tree, source.splitlines()


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


@dataclass(frozen=True)
class Definition:
    path: str
    qualname: str
    kind: str  # class, function, method or variable
    start: int  # decorators included
    end: int
    signature: str
    doc: str
    has_doctest: bool


def _signature(node: ast.AST, lines: list[str]) -> str:
    """The def or class line(s), up to the body."""
    last = max(node.lineno, node.body[0].lineno - 1) if node.body else node.lineno
    last = min(last, node.lineno + 5)
    return "\n".join(line.strip() for line in lines[node.lineno - 1 : last])


def _targets(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [name for element in node.elts for name in _targets(element)]
    return []


def definitions(path: str, tree: ast.Module, lines: list[str]) -> list[Definition]:
    """Classes, functions, methods and module or class variables, with qualified names."""
    found: list[Definition] = []

    def visit(body: list[ast.stmt], prefix: str, in_class: bool) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qualname = prefix + node.name
                if isinstance(node, ast.ClassDef):
                    kind = "class"
                else:
                    kind = "method" if in_class else "function"
                doc = ast.get_docstring(node) or ""
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                found.append(
                    Definition(
                        path,
                        qualname,
                        kind,
                        start,
                        node.end_lineno,
                        _signature(node, lines),
                        first_line(doc),
                        ">>>" in doc,
                    )
                )
                if isinstance(node, ast.ClassDef):
                    visit(node.body, qualname + ".", True)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                text = lines[node.lineno - 1].strip()[:160]
                for target in targets:
                    for name in _targets(target):
                        found.append(
                            Definition(
                                path,
                                prefix + name,
                                "variable",
                                node.lineno,
                                node.end_lineno,
                                text,
                                "",
                                False,
                            )
                        )
            elif isinstance(node, _BLOCKS):
                for block in ("body", "orelse", "finalbody"):
                    visit(getattr(node, block, []), prefix, in_class)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body, prefix, in_class)

    visit(tree.body, "", False)
    return found


def test_functions(path: str, tree: ast.Module) -> Iterator[tuple[str, ast.AST]]:
    """(pytest id, node) for each test function or method pytest collects by default."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test"):
                yield f"{path}::{node.name}", node
        elif isinstance(node, ast.ClassDef) and _is_test_class(node):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if member.name.startswith("test"):
                        yield f"{path}::{node.name}::{member.name}", member


def _is_test_class(node: ast.ClassDef) -> bool:
    bases = [b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in node.bases]
    return node.name.startswith("Test") or any(base.endswith("TestCase") for base in bases)


def used_names(node: ast.AST) -> set[str]:
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
        elif isinstance(child, ast.Attribute):
            names.add(child.attr)
        elif isinstance(child, ast.alias):
            names.add(child.asname or child.name.split(".")[-1])
    return names


@dataclass
class FileFacts:
    """What the live tools need from one Python file, from a single pass over its tree."""

    parses: bool
    definitions: list[Definition] = field(default_factory=list)
    names: dict[str, list[int]] = field(default_factory=dict)  # loaded or deleted names
    attributes: dict[str, list[int]] = field(default_factory=dict)  # at the attribute's line
    aliases: dict[str, list[int]] = field(default_factory=dict)  # import names and asnames
    tests: list[tuple[str, list[str]]] = field(default_factory=list)  # id after "path::"
    module_doctest: bool = False

    def to_json(self) -> dict:
        return {
            "parses": self.parses,
            "definitions": [list(astuple(d)) for d in self.definitions],
            "names": self.names,
            "attributes": self.attributes,
            "aliases": self.aliases,
            "tests": [[name, used] for name, used in self.tests],
            "module_doctest": self.module_doctest,
        }

    @classmethod
    def from_json(cls, data: dict) -> FileFacts:
        return cls(
            data["parses"],
            [Definition(*fields) for fields in data["definitions"]],
            data["names"],
            data["attributes"],
            data["aliases"],
            [(name, used) for name, used in data["tests"]],
            data["module_doctest"],
        )


def file_facts(path: str, tree: ast.Module | None, lines: list[str], kind: str) -> FileFacts:
    if tree is None:
        return FileFacts(parses=False)
    names: dict[str, set[int]] = {}
    attributes: dict[str, set[int]] = {}
    aliases: dict[str, set[int]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Store):
                names.setdefault(node.id, set()).add(node.lineno)
        elif isinstance(node, ast.Attribute):
            attributes.setdefault(node.attr, set()).add(node.end_lineno)
        elif isinstance(node, ast.alias):
            for name in {node.asname, node.name.split(".")[-1]} - {None}:
                aliases.setdefault(name, set()).add(node.lineno)
    tests = []
    if kind == "test":
        prefix = len(path) + 2
        tests = [
            (test_id[prefix:], sorted(used_names(node)))
            for test_id, node in test_functions(path, tree)
        ]
    return FileFacts(
        parses=True,
        definitions=definitions(path, tree, lines),
        names={name: sorted(found) for name, found in names.items()},
        attributes={name: sorted(found) for name, found in attributes.items()},
        aliases={name: sorted(found) for name, found in aliases.items()},
        tests=tests,
        module_doctest=">>>" in (ast.get_docstring(tree) or ""),
    )


def _saved_path(directory: Path, path: str) -> Path:
    return directory / (hashlib.sha1(path.encode("utf-8")).hexdigest() + ".json")


def _load_saved(path: str, key: Key) -> FileFacts | None:
    if _saved is None:
        return None
    file = _saved_path(_saved, path)
    if not file.exists():
        return None
    data = json.loads(file.read_text(encoding="utf-8"))
    if data.get("format") != FACTS_FORMAT or data.get("path") != path:
        return None
    if tuple(data["key"]) != key:
        return None  # the file changed since the index was built
    return FileFacts.from_json(data["facts"])


def facts_for(root: Path, path: str, kind: str, key: Key | None = None) -> FileFacts:
    """The file's facts: cached, else saved with the index while unchanged, else parsed now."""
    file = root / path
    key = key or _key(file)
    cached = _facts.get(file)
    if cached is not None and cached[0] == key:
        return cached[1]
    facts = _load_saved(path, key) if key is not None else None
    if facts is None:
        tree, lines = parse(file)
        facts = file_facts(path, tree, lines, kind)
    _facts[file] = (key, facts)
    return facts


def save_facts(root: Path, index_dir: Path) -> int:
    """Save every Python file's facts under ``index_dir``, keyed by the file's stat."""
    root = Path(root)
    directory = Path(index_dir) / FACTS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    keys = {}
    for path, kind, key in listing(root):
        file = root / path
        tree, lines = parse(file)
        facts = file_facts(path, tree, lines, kind)
        _facts[file] = (key, facts)
        record = {"format": FACTS_FORMAT, "path": path, "key": key, "facts": facts.to_json()}
        text = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        _saved_path(directory, path).write_bytes(text.encode("utf-8"))
        keys[path] = key
    (directory / LISTING_FILE).write_bytes(json.dumps(keys).encode("utf-8"))
    return len(keys)


def matches(definition: Definition, name: str) -> bool:
    """Whether a definition answers to ``name``: a plain, qualified or module-qualified name."""
    if definition.qualname == name or definition.qualname.endswith("." + name):
        return True
    if "." not in name:
        return False
    module = definition.path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    return f"{module}.{definition.qualname}".endswith(name)


@dataclass(frozen=True)
class Reference:
    path: str
    line: int
    text: str


def references(
    path: str, facts: FileFacts, lines: list[str], name: str, attributes_only: bool = False
) -> list[Reference]:
    """Lines that use ``name``: as a name, an attribute, or an import.

    Assignments to a plain name are left out: at module or class level they are definitions.
    With ``attributes_only``, plain names are left out too: a class member is used as
    ``obj.name``, and a bare ``name`` elsewhere is usually an unrelated local variable.
    """
    found: set[int] = set(facts.attributes.get(name, ())) | set(facts.aliases.get(name, ()))
    if not attributes_only:
        found |= set(facts.names.get(name, ()))
    return [Reference(path, line, lines[line - 1].strip()[:160]) for line in sorted(found)]


def find_definitions(
    root: Path, name: str, files: list[tuple[str, str, Key]] | None = None
) -> list[Definition]:
    leaf = name.split(".")[-1]
    found = []
    for path, kind, key in listing(root) if files is None else files:
        if leaf not in text_of(root / path, key):
            continue
        found += [d for d in facts_for(root, path, kind, key).definitions if matches(d, name)]
    return found


def find_symbol(root: Path, name: str) -> str:
    name = name.strip()
    leaf = name.split(".")[-1]
    files = listing(root)
    defs = find_definitions(root, name, files)
    members_only = bool(defs) and all("." in d.qualname for d in defs)
    refs: list[tuple[int, Reference]] = []
    for path, kind, key in files:
        text = text_of(root / path, key)
        if leaf not in text:
            continue
        facts = facts_for(root, path, kind, key)
        if not facts.parses:
            continue
        order = 0 if kind == "code" else 1  # code before tests
        found = references(path, facts, text.splitlines(), leaf, attributes_only=members_only)
        refs += [(order, ref) for ref in found]
    refs.sort(key=lambda item: (item[0], item[1].path, item[1].line))

    out = []
    if defs:
        out.append(f"Definitions of `{name}`:")
        for d in defs:
            lines = f"{d.start}" if d.start == d.end else f"{d.start}-{d.end}"
            out.append(f"- {d.path}:{lines}  {d.kind} {d.qualname}")
            out += [f"    {line}" for line in d.signature.splitlines()]
            if d.doc:
                out.append(f"    {d.doc}")
    else:
        out.append(f"No definition of `{name}` found in the repository's Python files.")
    if refs:
        out.append("")
        how = "attribute uses, matched by name" if members_only else "matched by name"
        out.append(f"References to `{leaf}` ({len(refs)}, {how}):")
        out += [f"- {ref.path}:{ref.line}  {ref.text}" for _, ref in refs[:MAX_REFERENCES]]
        if len(refs) > MAX_REFERENCES:
            out.append(f"- ... and {len(refs) - MAX_REFERENCES} more")
    elif defs:
        out.append("")
        out.append(f"No references to `{leaf}` found.")
    return "\n".join(out)

import warnings

from repopilot_eval.build import build_task
from repopilot_eval.leaklint import (
    Finding,
    SolutionMaterial,
    blocking,
    lint_issue,
    load_material,
    public_api,
    solution_tokens,
)

BASE = "0123456789abcdef0123456789abcdef01234567"
FIX = "fedcba9876543210fedcba9876543210fedcba98"

CORE_BASE = '''"""Core module."""

IPV6_LOOPBACK = "::1"


class Net:
    """A network."""

    def __init__(self, addr, flags=0):
        self.addr = addr

    def is_loopback(self):
        # Compare against the loopback constant.
        return self.addr == IPV6_LOOPBACK

    @property
    def netmask(self):
        return 1

    def _private(self):
        raise ValueError("old message about addresses")
'''

CORE_FIX = CORE_BASE.replace(
    "return self.addr == IPV6_LOOPBACK", "return self.addr in loopback_networks(IPV6_LOOPBACK)"
).replace(
    'raise ValueError("old message about addresses")',
    'raise TypeError(f"brand new message for {kind}")',
)

GOLD_PATCH = """diff --git a/pkg/core.py b/pkg/core.py
--- a/pkg/core.py
+++ b/pkg/core.py
@@ -12,7 +12,7 @@ class Net:
     def is_loopback(self):
         # Compare against the loopback constant.
-        return self.addr == IPV6_LOOPBACK
+        return self.addr in loopback_networks(IPV6_LOOPBACK)
"""

TEST_PATCH = """diff --git a/pkg/tests/test_core.py b/pkg/tests/test_core.py
--- a/pkg/tests/test_core.py
+++ b/pkg/tests/test_core.py
@@ -1,2 +1,6 @@
+def test_loopback_network_matches():
+    assert Net('::1/128').is_loopback() is True
"""


def material(**overrides) -> SolutionMaterial:
    fields = dict(
        base_sha=BASE,
        fix_sha=FIX,
        fix_subject="Fix loopback detection for networks (#222)",
        gold_patch=GOLD_PATCH,
        test_patch=TEST_PATCH,
        changed_sources=(("pkg/core.py", CORE_BASE, CORE_FIX),),
        public_names=frozenset({"Net", "is_loopback", "netmask", "addr", "flags"}),
        gold_files=("pkg/core.py",),
        hidden_files=("pkg/tests/test_core.py",),
    )
    fields.update(overrides)
    return SolutionMaterial(**fields)


def keys(findings: list[Finding], severity: str) -> set[str]:
    return {f.key for f in findings if f.severity == severity}


def test_public_api_reads_dunder_all_and_the_members_of_exported_definitions():
    sources = {
        "pkg/__init__.py": (
            "from pkg.core import Net, valid_str as valid_ip\n"
            "__all__ = ['Net', 'valid_ip', 'FLAG']\n"
        ),
        "pkg/core.py": CORE_BASE + "\n\ndef valid_str(text, strict=False):\n    return True\n",
    }

    names = public_api(sources, "pkg")

    assert {"Net", "valid_ip", "FLAG", "is_loopback", "netmask", "addr", "flags", "text"} <= names
    assert {"strict", "text"} <= names  # parameters of an aliased export
    assert not {"_private", "IPV6_LOOPBACK", "valid_str"} & names


def test_parsing_old_sources_emits_no_syntax_warnings():
    # Old netaddr modules have docstrings with invalid escapes such as '\*'.
    source = 'def f():\n    """Spec: \\*args"""\n    return 1\n'
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert public_api({"pkg/__init__.py": source}, "pkg") == frozenset({"f"})
        solution_tokens(source, source.replace("return 1", "return 2"))


def test_public_api_without_dunder_all_uses_imports_and_top_level_definitions():
    sources = {
        "pkg/__init__.py": "from pkg.core import Net\n\n\ndef helper(value):\n    return value\n",
        "pkg/core.py": CORE_BASE,
    }

    names = public_api(sources, "pkg")

    assert {"Net", "helper", "value", "is_loopback"} <= names
    assert "IPV6_LOOPBACK" not in names


def test_solution_tokens_skip_comments_and_docstrings():
    base = 'def f(x):\n    """Mentions SECRET_ONE."""\n    # mentions OTHER_ONE\n    return x\n'
    fix = (
        'def f(x):\n    """Mentions SECRET_ONE and NEW_DOC_NAME."""\n'
        "    # mentions OTHER_ONE and NEW_COMMENT_NAME\n    return helper_value(x)\n"
    )

    names, literals = solution_tokens(base, fix)

    assert "helper_value" in names
    assert not {"SECRET_ONE", "NEW_DOC_NAME", "OTHER_ONE", "NEW_COMMENT_NAME"} & names
    assert literals == set()


def test_solution_tokens_include_unchanged_names_on_changed_lines():
    # IPV6_LOOPBACK appears as often after the fix as before, but on a line the fix rewrites.
    names, _ = solution_tokens(CORE_BASE, CORE_FIX)
    assert "IPV6_LOOPBACK" in names


def test_solution_tokens_keep_new_literals_but_not_removed_ones():
    names, literals = solution_tokens(CORE_BASE, CORE_FIX)

    assert {"loopback_networks", "TypeError", "ValueError", "kind", "in"} <= names
    assert literals == {"brand new message for "}


def test_each_error_kind_is_reported():
    text = (
        "Introduced in FEDCBA98 and fixed later, see #222, issue 222, PR 223, gh-12 and "
        "https://github.com/netaddr/netaddr/pull/1. Changing it to "
        "self.addr in loopback_networks(IPV6_LOOPBACK) works. "
        "Fix loopback detection for networks."
    )

    found = keys(lint_issue(text, material()), "error")

    assert "commit-sha:fedcba98" in found
    assert {
        "github-reference:#222",
        "github-reference:issue 222",
        "github-reference:PR 223",
    } <= found
    assert {"github-reference:gh-12", "github-reference:github.com/netaddr"} <= found
    assert any(key.startswith("fix-code:") for key in found)
    assert "fix-subject:fix loopback detection for networks" in found


def test_each_warning_kind_is_reported():
    text = (
        "Maybe IPV6_LOOPBACK or loopback_networks is involved; the error says "
        "'brand new message for x'. See pkg/core.py, core.py and pkg.core. "
        "test_loopback_network_matches fails: Net('::1/128').is_loopback() is True"
    )

    found = keys(lint_issue(text, material()), "warning")

    assert {"solution-identifier:IPV6_LOOPBACK", "solution-identifier:loopback_networks"} <= found
    assert "new-literal:brand new message for" in found
    assert {
        "file-reference:pkg/core.py",
        "file-reference:core.py",
        "file-reference:pkg.core",
    } <= found
    assert "hidden-test-name:test_loopback_network_matches" in found
    assert any(key.startswith("hidden-test-line:") for key in found)


def test_symptoms_and_public_names_are_allowed():
    text = (
        "Net('::1/128').is_loopback() returns False although netmask and flags look right. "
        "At base it raises ValueError: old message about addresses. It should raise TypeError."
    )

    findings = lint_issue(text, material())

    assert [f for f in findings if f.severity in ("error", "warning")] == []


def test_plain_words_from_the_fix_are_info_only():
    text = "Please add a kind parameter."

    findings = lint_issue(text, material())

    assert keys(findings, "info") == {"solution-word:kind"}
    assert keys(findings, "warning") == set()


def test_a_copied_assignment_value_alone_is_a_warning_not_an_error():
    # The value on the right of `NAME = value` can be the very thing a user reports, such as
    # the one IPv6 loopback network; copying a whole statement stays an error.
    gold = GOLD_PATCH + "-IPV6_LOOPBACK = IPAddress('::1')\n+IPV6_LOOPBACK = IPNetwork('::1/128')\n"
    text = "IPNetwork('::1/128').is_loopback() returns False."

    findings = lint_issue(text, material(gold_patch=gold))

    assert keys(findings, "warning") >= {"fix-expression:IPNetwork('::1/128')"}
    assert keys(findings, "error") == set()
    statement = lint_issue("IPV6_LOOPBACK = IPNetwork('::1/128')", material(gold_patch=gold))
    assert any(f.kind == "fix-code" for f in statement)


def test_a_partial_copy_of_a_fix_expression_is_an_error():
    text = "Use self.addr in loopback_networks(IPV6_LOOPBACK) instead."
    assert any(f.kind == "fix-code" for f in lint_issue(text, material()))


def test_blocking_ignores_info_and_acknowledged_warnings_but_never_errors():
    findings = [
        Finding("error", "commit-sha", "fedcba98", ""),
        Finding("warning", "file-reference", "pkg.core", ""),
        Finding("warning", "solution-identifier", "IPV6_LOOPBACK", ""),
        Finding("info", "solution-word", "kind", ""),
    ]
    acknowledged = {"file-reference:pkg.core", "commit-sha:fedcba98"}

    assert [f.key for f in blocking(findings, acknowledged)] == [
        "commit-sha:fedcba98",
        "solution-identifier:IPV6_LOOPBACK",
    ]


def test_load_material_reads_the_fixture_task(calc, mirror, spec, tmp_path):
    task = build_task(mirror, calc.fix, "calc-t01", "test", tmp_path / "tasks", spec)

    loaded = load_material(task, tmp_path / "tasks" / "calc-t01", mirror, spec)

    assert loaded.fix_sha == calc.fix
    assert [path for path, _, _ in loaded.changed_sources] == ["calc/__init__.py"]  # .bin skipped
    assert {"add", "clamp", "value", "low", "high"} <= loaded.public_names
    leak = "clamp(50, 0, 10) returns 50. Fix: max(low, min(value, high))"
    assert any(f.kind == "fix-code" for f in lint_issue(leak, loaded))
    clean = "clamp(50, 0, 10) returns 50 but should return 10, the upper bound."
    assert blocking(lint_issue(clean, loaded), set()) == []

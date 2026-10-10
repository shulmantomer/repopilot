"""The kit lint: every text the kit shows Claude must be repo-agnostic and must not leak.

It collects the kit's texts (the server instructions, the tool descriptions, and every file in
the plugin) and checks that:
- the issue leak lint (ADR-009) finds no error and no warning against any test task;
- no text names the eval's repository;
- no skill or agent sets a ``model`` or an ``effort`` (PROTOCOL v1, section 3);
- skill listings fit in 1,536 characters, and the server's texts in 2,048.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from repopilot_eval.leaklint import SolutionMaterial, lint_issue

KIT_SUFFIXES = (".md", ".json", ".py")
SKILL_LISTING_CHARS = 1536
MCP_TEXT_CHARS = 2048


@dataclass(frozen=True)
class KitProblem:
    text: str  # which kit text
    problem: str


def kit_texts(plugin_dir: Path) -> dict[str, str]:
    """Every text the kit can put in front of Claude, by name."""
    from repopilot.tools import DEFINITIONS, INSTRUCTIONS

    texts = {"server instructions": INSTRUCTIONS}
    for tool in DEFINITIONS:
        texts[f"tool {tool['name']}"] = tool["description"]
        for name, schema in tool["inputSchema"].get("properties", {}).items():
            texts[f"tool {tool['name']}.{name}"] = schema.get("description", "")
    for path in sorted(plugin_dir.rglob("*")):
        if path.is_file() and path.suffix in KIT_SUFFIXES:
            texts[path.relative_to(plugin_dir).as_posix()] = path.read_text(encoding="utf-8")
    return texts


def frontmatter(text: str) -> dict:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    return (yaml.safe_load(text[4:end]) or {}) if end > 0 else {}


def static_problems(texts: Mapping[str, str], repo_names: tuple[str, ...]) -> list[KitProblem]:
    problems = []
    for name, text in texts.items():
        for repo in repo_names:
            if repo.lower() in text.lower():
                problems.append(KitProblem(name, f"names the eval's repository, {repo}"))
        if name.startswith(("skills/", "agents/")) and name.endswith(".md"):
            meta = frontmatter(text)
            if not meta.get("description"):
                problems.append(KitProblem(name, "has no description"))
            for key in ("model", "effort"):
                if key in meta:
                    problems.append(KitProblem(name, f"sets {key} (PROTOCOL v1, section 3)"))
            if name.startswith("skills/"):
                listing = f"{meta.get('description', '')} {meta.get('when_to_use', '')}".strip()
                if len(listing) > SKILL_LISTING_CHARS:
                    problems.append(
                        KitProblem(name, f"the skill listing has {len(listing)} characters")
                    )
        if (name == "server instructions" or name.startswith("tool ")) and len(
            text
        ) > MCP_TEXT_CHARS:
            problems.append(KitProblem(name, f"{len(text)} characters, over {MCP_TEXT_CHARS}"))
    return problems


def leak_problems(
    texts: Mapping[str, str], materials: Mapping[str, SolutionMaterial]
) -> list[KitProblem]:
    problems = []
    for task_id, material in sorted(materials.items()):
        for name, text in texts.items():
            for finding in lint_issue(text, material):
                if finding.severity in ("error", "warning"):
                    problems.append(
                        KitProblem(name, f"{task_id}: {finding.severity} {finding.key}")
                    )
    return problems

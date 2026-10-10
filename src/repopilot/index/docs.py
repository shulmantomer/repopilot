"""Docs and config files: sections by heading, table or make target."""

from __future__ import annotations

import re

from repopilot.index.chunks import Chunk, sections

# reStructuredText section adornment: one punctuation character repeated, at least 3 times.
_ADORNMENT = re.compile(r"^([=\-~^\"'`#*+:.!$%&,;/<>?@\\_|])\1{2,}\s*$")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TABLE = re.compile(r"^\[([^\]]+)\]\s*$")
_TARGET = re.compile(r"^([A-Za-z0-9_.][A-Za-z0-9_.\-/]*)\s*:(?!=)")
_WHOLE_FILE_LINES = 200


def _rst_starts(lines: list[str]) -> list[tuple[int, str]]:
    starts = []
    for i in range(len(lines) - 1):  # i is 0-based; a heading needs a line below it
        title = lines[i].strip()
        if not title or _ADORNMENT.match(lines[i]) or not _ADORNMENT.match(lines[i + 1]):
            continue
        overline = i > 0 and _ADORNMENT.match(lines[i - 1])
        starts.append((i if overline else i + 1, title))  # 1-based line of the section start
    return starts


def _md_starts(lines: list[str]) -> list[tuple[int, str]]:
    starts, fenced = [], False
    for number, line in enumerate(lines, 1):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        match = None if fenced else _MD_HEADING.match(line)
        if match:
            starts.append((number, match.group(2)))
    return starts


def doc_chunks(path: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    if path.lower().endswith((".md", ".markdown")):
        starts = _md_starts(lines)
    else:
        starts = _rst_starts(lines)
    return sections("doc", path, lines, starts)


def config_chunks(path: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    starts: list[tuple[int, str]] = []
    if name in ("makefile", "gnumakefile") or name.endswith(".mk"):
        for number, line in enumerate(lines, 1):
            match = _TARGET.match(line)
            if match:
                starts.append((number, f"{match.group(1)}:"))
    elif name.endswith((".toml", ".ini", ".cfg")):
        starts = [(n, line.strip()) for n, line in enumerate(lines, 1) if _TABLE.match(line)]
    else:
        # Small files (requirements, CI workflows) stay whole; long ones split into windows.
        starts = [(n, "") for n in range(1, len(lines) + 1, _WHOLE_FILE_LINES)]
    return sections("config", path, lines, starts)

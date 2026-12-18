"""Cuts one cited part out of a Markdown document's bytes.

A part is a section under a heading, or one `- **<identifier>:**` rule bullet with its indented
block. Lines inside a fenced code block are never headings or bullets. A part is the document's own
line bytes, endings included: only the matching decodes a line, so bytes that are not UTF-8 pass
through unchanged.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from kensai.domain.indented_block import indented_children

__all__ = [
    "Heading",
    "headings",
    "rule",
    "section",
    "section_heading",
    "unfenced_lines",
    "without_trailing_blank_lines",
]

_HEADING = re.compile(r"(#{1,6}) (.*)")
_FENCE = re.compile(r"(`{3,})[^`]*$|(~{3,})")
_CITABLE_LEVELS = range(2, 7)
_RULE_LINE = "---"


@dataclass(frozen=True)
class Heading:
    """One heading outside a fence. `line` is its 0-based line; `end` is the line after its part's
    last one, before trailing blank lines are dropped."""

    level: int
    text: str
    line: int
    end: int


def unfenced_lines(document: bytes) -> tuple[tuple[int, str], ...]:
    """Each line outside a fenced block, as its 0-based index and its text with no line ending."""
    found: list[tuple[int, str]] = []
    opener = ""
    for index, raw in enumerate(document.splitlines()):
        line = raw.decode("utf-8", "replace")
        stripped = line.strip()
        if opener:
            # Only a run of the opener's own character, at least as long, closes a fence.
            if stripped.startswith(opener) and not stripped.strip(opener[0]):
                opener = ""
        elif fence := _FENCE.match(stripped):
            opener = fence.group(1) or fence.group(2)
        else:
            found.append((index, line))
    return tuple(found)


def headings(document: bytes) -> tuple[Heading, ...]:
    """Every heading outside a fence, in order."""
    marks: list[tuple[int, int, str]] = []
    rules: list[int] = []
    for index, line in unfenced_lines(document):
        if line == _RULE_LINE:
            rules.append(index)
        elif match := _HEADING.match(line):
            marks.append((index, len(match.group(1)), match.group(2).rstrip()))
    total = len(document.splitlines())
    return tuple(
        Heading(level, text, line, _part_end(line, level, marks, rules, total))
        for line, level, text in marks
    )


def _part_end(
    line: int, level: int, marks: list[tuple[int, int, str]], rules: list[int], total: int
) -> int:
    ends = [other for other, other_level, _ in marks if other > line and other_level <= level]
    ends.extend(other for other in rules if other > line)
    return min(ends, default=total)


def without_trailing_blank_lines(lines: list[bytes]) -> list[bytes]:
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    return lines[:end]


def section_heading(document: bytes, text: str) -> Heading | None:
    """The one heading of level 2 to 6 that reads `text`, or `None` when no heading or more than
    one reads it."""
    matches = [
        heading for heading in headings(document)
        if heading.level in _CITABLE_LEVELS and heading.text == text.rstrip()
    ]
    return matches[0] if len(matches) == 1 else None


def section(document: bytes, text: str) -> bytes | None:
    """The part under the heading `section_heading` picks out, or `None` when it picks out none."""
    heading = section_heading(document, text)
    if heading is None:
        return None
    lines = document.splitlines(keepends=True)
    return b"".join(without_trailing_blank_lines(lines[heading.line:heading.end]))


def rule(document: bytes, identifier: str) -> bytes | None:
    """The one `- **<identifier>:**` bullet with its indented block, or `None` when there is none
    or more than one."""
    bullet = f"- **{identifier}:**"
    matches = [
        index for index, line in unfenced_lines(document) if line.lstrip().startswith(bullet)
    ]
    if len(matches) != 1:
        return None
    lines = document.splitlines(keepends=True)
    texts = [line.decode("utf-8", "replace").rstrip("\r\n") for line in lines]
    held = [matches[0], *indented_children(texts, matches[0])]
    return b"".join(without_trailing_blank_lines([lines[index] for index in held]))

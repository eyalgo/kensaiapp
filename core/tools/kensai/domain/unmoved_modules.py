"""The queue of unmoved modules — what it lists, the five parts, and what its text gets wrong.

A module is a Python or shell file under one of `MODULE_ROOTS` that has not been moved onto the
layers: `is_module` is the listing command written in the queue file's prose, as a predicate over
a path git tracks. `part_of` gives the part a path sits under, and `parse_queue` reads the queue's
text and names every fault of its structure.

Pure: it is handed text and paths, and reaches nothing.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from types import MappingProxyType

QUEUE_PATH = "core/tools/unmoved_modules.md"
MODULE_ROOTS = ("core/tools", "core/launchers", ".claude/hooks")
LAYER_FOLDERS = ("core/tools/kensai/", "core/tools/testing/")
"""The folders a module moves to; a file under one of them is never listed."""


class Part(IntEnum):
    """The queue's five parts, by the number each heading states."""

    ISOLATION_CHECK_AND_GUARDRAILS = 1
    PROCESS_TOOLS = 2
    OTHER_TOOLS = 3
    LAUNCHERS = 4
    HOOKS = 5


_PART_ONE_FILES = frozenset()
_PART_TWO_FILES = frozenset(
    f"core/tools/{name}"
    for name in (
        "agent_run.py",
        "build_idea.py",
        "codex_skill_run.py",
        "completion_shim.py",
        "detach_process_watcher.sh",
        "detach_watcher.sh",
        "detached_sequence.py",
        "gate_suite.py",
        "launcher_telemetry_test_support.py",
        "walk_stop.py",
        "watch_agent.py",
    )
)
_TOOL_LAUNCHERS = frozenset(
    f"core/tools/launch-{name}.sh" for name in ("apply-packet", "audit", "fix-author")
)

# git's pathspec `*` matches `/` too, so one pattern runs over the whole path.
_MODULE_PATH = re.compile(
    rf"(?:{'|'.join(map(re.escape, MODULE_ROOTS))})/.*\.(?:py|sh)", re.DOTALL
)

_HEADING_LINE = re.compile(r"## Part ([1-5]) — .+")
_TOTAL_LINE = re.compile(r"\*\*Total:\*\* ([0-9]+)")
_COUNT_LINE = re.compile(r"\*\*Count:\*\* ([0-9]+)")
_ENTRY_LINE = re.compile(r"- `([^`]+)`")
_ENTRY_START = "- "

_LISTED_TWICE = "{path}: the queue lists this path more than once."
_ABOVE_FIRST_PART = (
    "{path}: the queue lists this path above its first part heading, so it sits under no part."
)
_WRONG_PART = (
    "{path}: the queue lists this path under part {listed}, "
    "and its path puts it under part {belongs}."
)
_NOT_AN_ENTRY = (
    "{queue}:{line}: this line starts with a dash but is not an entry. "
    "An entry is a dash, a space and the path in backticks."
)
_NO_TOTAL = (
    "{queue}: the queue has no total line, **Total:** and a number, above its first part heading."
)
_REPEATED_TOTAL = "{queue}: the queue has more than one total line."
_NO_HEADING = "{queue}: the queue has no heading for part {k}."
_REPEATED_HEADING = "{queue}: the queue has more than one heading for part {k}."
_NO_COUNT = "{queue}: part {k} has no count line, **Count:** and a number, under its heading."
_REPEATED_COUNT = "{queue}: part {k} has more than one count line."
_WRONG_COUNT = (
    "{queue}: part {k} states a count of {stated}, and the number of its entries is {actual}."
)
_WRONG_TOTAL = (
    "{queue}: the stated total is {stated}, and the five stated counts add up to {sum}."
)


def is_module(path: str) -> bool:
    """True when the queue's listing command would print `path`, given that git tracks it."""
    if _MODULE_PATH.fullmatch(path) is None or path.startswith(LAYER_FOLDERS):
        return False
    name = path.rpartition("/")[2]
    return not (name.startswith("test_") or name == "conftest.py")


def part_of(path: str) -> Part:
    """The part a module path sits under; a path that is no module is answered all the same."""
    if path in _PART_ONE_FILES:
        return Part.ISOLATION_CHECK_AND_GUARDRAILS
    if path in _PART_TWO_FILES:
        return Part.PROCESS_TOOLS
    if path in _TOOL_LAUNCHERS or path.startswith("core/launchers/"):
        return Part.LAUNCHERS
    if path.startswith(".claude/hooks/"):
        return Part.HOOKS
    return Part.OTHER_TOOLS



@dataclass(frozen=True)
class Queue:
    """What a queue text holds and what it gets wrong."""

    entries: tuple[tuple[str, Part | None], ...]
    """Each entry's path and the part it sits under, in file order, a duplicate kept. The part is
    `None` for an entry above the first part heading: the queue still lists its path."""
    counts: Mapping[Part, int]
    """Each part's stated count, the first where it is repeated; a part that states none is out."""
    total: int | None
    """The total stated above the first part heading, or `None`."""
    findings: tuple[str, ...]
    """One refusal line per structural fault: those naming an entry first, sorted by path."""

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(path for path, _ in self.entries)


@dataclass(frozen=True)
class _Lines:
    """The lines of a queue text that carry data, before anything is judged."""

    entries: tuple[tuple[str, Part | None], ...]
    headings: tuple[Part, ...]
    counts: Mapping[Part, list[int]]
    totals_above_parts: tuple[int, ...]
    total_line_count: int
    malformed: tuple[int, ...]


def parse_queue(text: str) -> Queue:
    """Read a queue text; every fault of its structure is a finding.

    A line that is neither a part heading, a total, a count nor an entry is prose and is ignored,
    unless it starts with a dash and a space.
    """
    lines = _read_lines(text)
    counts = {part: stated[0] for part, stated in lines.counts.items() if stated}
    total = next(iter(lines.totals_above_parts), None)
    findings = (
        *_entry_findings(lines.entries),
        *(_NOT_AN_ENTRY.format(queue=QUEUE_PATH, line=number) for number in lines.malformed),
        *_total_line_findings(lines),
        *(finding for part in Part for finding in _part_findings(part, lines)),
        *_total_sum_findings(total, counts),
    )
    return Queue(lines.entries, MappingProxyType(counts), total, findings)


def _read_lines(text: str) -> _Lines:
    entries: list[tuple[str, Part | None]] = []
    headings: list[Part] = []
    counts: dict[Part, list[int]] = {part: [] for part in Part}
    totals_above_parts: list[int] = []
    total_line_count = 0
    malformed: list[int] = []
    current: Part | None = None
    for number, line in enumerate(text.split("\n"), start=1):
        content = line.rstrip()
        if heading := _HEADING_LINE.fullmatch(content):
            current = Part(int(heading[1]))
            headings.append(current)
        elif total := _TOTAL_LINE.fullmatch(content):
            total_line_count += 1
            if current is None:
                totals_above_parts.append(int(total[1]))
        elif entry := _ENTRY_LINE.fullmatch(content):
            entries.append((entry[1], current))
        elif line.startswith(_ENTRY_START):
            malformed.append(number)
        elif current is not None and (count := _COUNT_LINE.fullmatch(content)):
            counts[current].append(int(count[1]))
    return _Lines(
        tuple(entries),
        tuple(headings),
        counts,
        tuple(totals_above_parts),
        total_line_count,
        tuple(malformed),
    )


def _entry_findings(entries: tuple[tuple[str, Part | None], ...]) -> list[str]:
    listed = Counter(path for path, _ in entries)
    findings: list[str] = []
    for path, part in sorted(entries, key=lambda entry: entry[0]):
        if listed[path] > 1:
            findings.append(_LISTED_TWICE.format(path=path))
        if part is None:
            findings.append(_ABOVE_FIRST_PART.format(path=path))
        elif part is not part_of(path):
            findings.append(
                _WRONG_PART.format(path=path, listed=part.value, belongs=part_of(path).value)
            )
    return list(dict.fromkeys(findings))


def _total_line_findings(lines: _Lines) -> list[str]:
    if lines.total_line_count > 1:
        return [_REPEATED_TOTAL.format(queue=QUEUE_PATH)]
    if not lines.totals_above_parts:
        return [_NO_TOTAL.format(queue=QUEUE_PATH)]
    return []


def _part_findings(part: Part, lines: _Lines) -> list[str]:
    """What one part's heading and count line get wrong; a part with no heading says only that."""
    headings = lines.headings.count(part)
    if headings == 0:
        return [_NO_HEADING.format(queue=QUEUE_PATH, k=part.value)]
    findings: list[str] = []
    if headings > 1:
        findings.append(_REPEATED_HEADING.format(queue=QUEUE_PATH, k=part.value))
    stated = lines.counts[part]
    if not stated:
        return [*findings, _NO_COUNT.format(queue=QUEUE_PATH, k=part.value)]
    if len(stated) > 1:
        findings.append(_REPEATED_COUNT.format(queue=QUEUE_PATH, k=part.value))
    actual = sum(1 for _, listed_under in lines.entries if listed_under is part)
    if stated[0] != actual:
        findings.append(
            _WRONG_COUNT.format(queue=QUEUE_PATH, k=part.value, stated=stated[0], actual=actual)
        )
    return findings


def _total_sum_findings(total: int | None, counts: Mapping[Part, int]) -> list[str]:
    """The stated total against the five stated counts; silent while either side is unstated."""
    if total is None or len(counts) < len(Part) or total == sum(counts.values()):
        return []
    return [_WRONG_TOTAL.format(queue=QUEUE_PATH, stated=total, sum=sum(counts.values()))]

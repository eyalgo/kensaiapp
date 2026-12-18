"""Decides what one task's slice of a change holds, or why it cannot be cut.

A task's slice is its block of the plan and each part of the design and the spec that its
`**Cites:**` block names; a change with no plan has one piece of work, cited by the design's header.
The plan's task numbers, its lines outside every task, the design headings the plan cites, the
saved coverage and the output's layout are decided here too.

WHY THIS EXISTS: every developer run read the three documents whole, so what a run was given grew
with the change. A slice never holds less than what is cited: anything that cannot be cut refuses
the whole slice and says why.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from kensai.domain.document_parts import (
    Heading,
    headings,
    rule,
    section,
    section_heading,
    unfenced_lines,
    without_trailing_blank_lines,
)
from kensai.domain.labelled_line import bare_line, labelled_value
from kensai.domain.review_result import language_block

__all__ = [
    "Part",
    "Refusal",
    "Slice",
    "Source",
    "change_level",
    "cited_design_headings",
    "coverage_part",
    "needs_no_plan",
    "render",
    "task_list",
    "task_slice",
    "unit_slice",
]

PLAN_FILE = "tl_instruction.md"

_TASK_REFUSED = "task_slice: refused task {number} — "
NO_PLAN = _TASK_REFUSED + "the change holds no tl_instruction.md"
NO_SUCH_TASK = _TASK_REFUSED + "tl_instruction.md holds no Task {number}"
TASK_HELD_TWICE = _TASK_REFUSED + "tl_instruction.md holds Task {number} more than once"
NO_CITES_LINE = (
    "task_slice: refused {what} — it names no citation, because it has no **Cites:** line"
)
NO_CITATION_OF = "task_slice: refused {what} — it names no citation of {document}"
NO_CITATION_OF_EITHER = (
    "task_slice: refused {what} — it names no citation of change_design.md or of change_spec.md"
)
NAMES_NEITHER = "task_slice: refused {what} — the citation '{entry}' names neither design nor spec"
ZERO_BESIDE_ANOTHER = (
    "task_slice: refused {what} — the citation '{entry}' is a zero form beside another citation "
    "of {document}"
)
DOCUMENT_ABSENT = (
    "task_slice: refused {what} — the citation '{entry}' names {document}, which the change does "
    "not hold"
)
PICKS_OUT_NO_PART = (
    "task_slice: refused {what} — the citation '{entry}' picks out no single part of {document}"
)
UNIT_NO_DESIGN = "task_slice: refused unit — the change holds no change_design.md"
UNIT_HAS_PLAN = (
    "task_slice: refused unit — the Needs a plan: line of change_design.md does not read no, so "
    "the change is sliced by task"
)

CHANGE_LEVEL_NO_PLAN = (
    "task_slice: refused change-level — the change holds no tl_instruction.md"
)
TASKS_NO_PLAN = "task_slice: refused tasks — the change holds no tl_instruction.md"

NO_COUNTING_RESULT = (
    "No saved review result counts, so this slice holds no saved Language resolution: block and "
    "no saved Design coverage: line."
)
COVERAGE_HEADING = "==> Saved review coverage <=="

TASK_HEADING = "==> Task {number} — tl_instruction.md <=="
HEADER_HEADING = "==> Header — change_design.md <=="
CITED_HEADING = "==> {target} — {document} <=="

_CITES_LINE = "**Cites:**"
_ENTRY_PREFIX = "- "
_ENTRY = re.compile(r"- (design|spec) (.+)")
_SECTION_TARGET = "§ "
_ZERO_TARGET = re.compile(r"none — \S")
_TASK_TITLE = re.compile(r"Task (\d+)\b")
_TASK_LEVEL = 3
_BLOCK_END_LEVELS = (2, 3)
_RULE_LINE = b"---"
_COVERAGE_LABEL = "Design coverage:"


class Source(str, Enum):
    """A document a citation names, by the word the entry uses."""

    DESIGN = "design"
    SPEC = "spec"

    @property
    def file(self) -> str:
        return f"change_{self.value}.md"


@dataclass(frozen=True)
class Part:
    """One part of a slice: the line printed above it, and its bytes."""

    heading: str
    body: bytes


@dataclass(frozen=True)
class Slice:
    parts: tuple[Part, ...]


@dataclass(frozen=True)
class Refusal:
    """Why no slice can be cut; `line` is the whole stderr line."""

    line: str


@dataclass(frozen=True)
class _Entry:
    """One `- design <target>` or `- spec <target>` line. `line` is it as written."""

    line: str
    source: Source
    target: str

    @property
    def is_zero(self) -> bool:
        return _ZERO_TARGET.match(self.target) is not None


@dataclass(frozen=True)
class _Block:
    """One task's lines in the plan: `start` is its heading's line, `end` the line after it."""

    number: int
    start: int
    end: int


def task_slice(
    plan: bytes | None, documents: Mapping[Source, bytes | None], number: int
) -> Slice | Refusal:
    """The block of task `number`, then each part it cites, in entry order."""
    if plan is None:
        return Refusal(NO_PLAN.format(number=number))
    blocks = [block for block in _task_blocks(plan) if block.number == number]
    if len(blocks) != 1:
        template = TASK_HELD_TWICE if blocks else NO_SUCH_TASK
        return Refusal(template.format(number=number))
    lines = plan.splitlines(keepends=True)[blocks[0].start:blocks[0].end]
    block = b"".join(_without_trailing_separators(lines))
    head = Part(TASK_HEADING.format(number=number), block)
    return _with_cited_parts(head, block, documents, f"task {number}")


def unit_slice(documents: Mapping[Source, bytes | None]) -> Slice | Refusal:
    """The header of a no-plan design, then each part it cites, in entry order."""
    design = documents[Source.DESIGN]
    if design is None:
        return Refusal(UNIT_NO_DESIGN)
    if not needs_no_plan(design):
        return Refusal(UNIT_HAS_PLAN)
    header = _header(design)
    return _with_cited_parts(Part(HEADER_HEADING, header), header, documents, "unit")


def change_level(plan: bytes | None) -> bytes | Refusal:
    """Every line of the plan outside every task block, in file order."""
    if plan is None:
        return Refusal(CHANGE_LEVEL_NO_PLAN)
    in_task = {line for block in _task_blocks(plan) for line in range(block.start, block.end)}
    lines = plan.splitlines(keepends=True)
    return b"".join(line for index, line in enumerate(lines) if index not in in_task)


def task_list(plan: bytes | None) -> bytes | Refusal:
    """Each task number the plan's blocks hold, once, ascending, one per line. Empty for a plan
    holding none."""
    if plan is None:
        return Refusal(TASKS_NO_PLAN)
    numbers = sorted({block.number for block in _task_blocks(plan)})
    return "".join(f"{number}\n" for number in numbers).encode()


def cited_design_headings(plan: bytes | None, design: bytes) -> tuple[Heading, ...]:
    """The design headings the counting `design §` entries pick out. A no-plan design counts its
    header's entries, any other every task's, and none when there is no plan."""
    return tuple(
        heading
        for block in _citing_blocks(plan, design)
        for heading in _cited_design_headings(block, design)
    )


def coverage_part(result: bytes | None, counts: bool) -> Part:
    """The saved result's language block and coverage line, both as saved, or the line saying that
    none counts."""
    if result is None or not counts:
        return Part(COVERAGE_HEADING, f"{NO_COUNTING_RESULT}\n".encode())
    block = language_block(result)
    coverage = next(
        (
            line for line in result.splitlines(keepends=True)
            if bare_line(line.decode("utf-8", "replace")).startswith(_COVERAGE_LABEL)
        ),
        None,
    )
    if coverage is not None and coverage not in block.splitlines(keepends=True):
        block += coverage
    return Part(COVERAGE_HEADING, block)


def render(found: Slice, coverage: Part) -> bytes:
    """Each part's heading line and then its body, the coverage last, every part ending on a
    newline."""
    printed = []
    for part in (*found.parts, coverage):
        ends_a_line = part.body.endswith((b"\n", b"\r"))
        body = part.body if ends_a_line else part.body + b"\n"
        printed.append(part.heading.encode() + b"\n" + body)
    return b"".join(printed)


def needs_no_plan(design: bytes | None) -> bool:
    """Whether the first word of the design's `**Needs a plan:**` value is `no`."""
    if design is None:
        return False
    value = labelled_value(design.decode("utf-8", "replace").splitlines(), "**Needs a plan:**")
    return value is not None and value.split()[:1] == ["no"]


def _task_blocks(plan: bytes) -> tuple[_Block, ...]:
    """Each `### Task <N>` heading, bounded as the chain bounds it: up to the next heading of
    level 2 or 3."""
    found = headings(plan)
    total = len(plan.splitlines())
    blocks = []
    for index, heading in enumerate(found):
        title = _TASK_TITLE.match(heading.text)
        if heading.level != _TASK_LEVEL or title is None:
            continue
        end = next(
            (later.line for later in found[index + 1:] if later.level in _BLOCK_END_LEVELS),
            total,
        )
        blocks.append(_Block(int(title.group(1)), heading.line, end))
    return tuple(blocks)


def _without_trailing_separators(lines: list[bytes]) -> list[bytes]:
    """`lines` without the blank and `---` lines they end on, so that a task added after this one,
    behind either, changes none of its bytes."""
    end = len(lines)
    while end and lines[end - 1].strip() in (b"", _RULE_LINE):
        end -= 1
    return lines[:end]


def _header(design: bytes) -> bytes:
    lines = design.splitlines(keepends=True)
    second_level = {heading.line for heading in headings(design) if heading.level == 2}
    end = next(
        (
            index for index, text in unfenced_lines(design)
            if index in second_level or text == _RULE_LINE.decode()
        ),
        len(lines),
    )
    return b"".join(without_trailing_blank_lines(lines[:end]))


def _citing_blocks(plan: bytes | None, design: bytes) -> tuple[bytes, ...]:
    """The blocks whose citations count towards the design coverage."""
    if needs_no_plan(design):
        return (_header(design),)
    if plan is None:
        return ()
    lines = plan.splitlines(keepends=True)
    return tuple(b"".join(lines[block.start:block.end]) for block in _task_blocks(plan))


def _cited_design_headings(block: bytes, design: bytes) -> tuple[Heading, ...]:
    """The design headings the block's `design §` entries pick out."""
    matches = (_ENTRY.fullmatch(line.rstrip()) for line in _cited_lines(block) or ())
    found = (
        section_heading(design, match.group(2)[len(_SECTION_TARGET):])
        for match in matches
        if match and match.group(1) == Source.DESIGN.value
        and match.group(2).startswith(_SECTION_TARGET)
    )
    return tuple(heading for heading in found if heading is not None)


def _cited_lines(block: bytes) -> tuple[str, ...] | None:
    """The entry lines under the block's `**Cites:**` line, or `None` when it has no such line."""
    lines = unfenced_lines(block)
    for position, (index, line) in enumerate(lines):
        if line.rstrip() == _CITES_LINE:
            entries: list[str] = []
            for offset, (following, text) in enumerate(lines[position + 1:], start=1):
                if following != index + offset or not text.startswith(_ENTRY_PREFIX):
                    break
                entries.append(text)
            return tuple(entries)
    return None


def _entries(block: bytes, what: str) -> tuple[_Entry, ...] | Refusal:
    """The block's citations, judged together before any part is cut."""
    written = _cited_lines(block)
    if written is None:
        return Refusal(NO_CITES_LINE.format(what=what))
    entries = []
    for line in written:
        match = _ENTRY.fullmatch(line.rstrip())
        if match is None:
            return Refusal(NAMES_NEITHER.format(what=what, entry=line))
        entries.append(_Entry(line, Source(match.group(1)), match.group(2)))
    return _refused_entry_set(entries, what) or tuple(entries)


def _refused_entry_set(entries: Sequence[_Entry], what: str) -> Refusal | None:
    """Why the entries do not speak for both documents, or `None` when they do."""
    missing = [source for source in Source if all(entry.source is not source for entry in entries)]
    if len(missing) == len(Source):
        return Refusal(NO_CITATION_OF_EITHER.format(what=what))
    if missing:
        return Refusal(NO_CITATION_OF.format(what=what, document=missing[0].file))
    for entry in entries:
        if entry.is_zero and sum(other.source is entry.source for other in entries) > 1:
            return Refusal(
                ZERO_BESIDE_ANOTHER.format(what=what, entry=entry.line, document=entry.source.file)
            )
    return None


def _with_cited_parts(
    head: Part, block: bytes, documents: Mapping[Source, bytes | None], what: str
) -> Slice | Refusal:
    entries = _entries(block, what)
    if isinstance(entries, Refusal):
        return entries
    parts = [head]
    for entry in entries:
        if entry.is_zero:
            continue
        cut = _cut(entry, documents[entry.source], what)
        if isinstance(cut, Refusal):
            return cut
        parts.append(cut)
    return Slice(tuple(parts))


def _cut(entry: _Entry, document: bytes | None, what: str) -> Part | Refusal:
    names = {"what": what, "entry": entry.line, "document": entry.source.file}
    if document is None:
        return Refusal(DOCUMENT_ABSENT.format(**names))
    if entry.target.startswith(_SECTION_TARGET):
        body = section(document, entry.target[len(_SECTION_TARGET):])
    else:
        body = rule(document, entry.target)
    if body is None:
        return Refusal(PICKS_OUT_NO_PART.format(**names))
    return Part(CITED_HEADING.format(target=entry.target, document=entry.source.file), body)

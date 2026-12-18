"""Says which parts of a change's design no counting citation reaches, as the `Design coverage:`
line.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence, Set

from kensai.domain.document_parts import Heading, headings
from kensai.domain.task_slice import Refusal, cited_design_headings

__all__ = [
    "COVERAGE_NO_DESIGN",
    "DESIGN_COVERED",
    "DESIGN_OMITTED",
    "OWN_TEXT_OMITTED",
    "design_coverage",
]

COVERAGE_NO_DESIGN = "task_slice: refused coverage — the change holds no change_design.md"
DESIGN_COVERED = "- Design coverage: the instruction covers change_design.md"
DESIGN_OMITTED = (
    "- Design coverage: the instruction omits {parts} of change_design.md, which no citation covers"
)
OWN_TEXT_OMITTED = "§ {heading} (its text above its first sub-heading)"

_ITEM_PREFIX = "§ "
_NUMBERED_PART = re.compile(r"\d+\.")


def design_coverage(plan: bytes | None, design: bytes | None) -> str | Refusal:
    """The `Design coverage:` line, newline included: what of the design's numbered parts no
    citation reaches. A no-plan design is covered by its unit's citations, any other by every
    task's."""
    if design is None:
        return Refusal(COVERAGE_NO_DESIGN)
    cited = {heading.line for heading in cited_design_headings(plan, design)}
    found = headings(design)
    lines = design.splitlines()
    omitted = [
        item
        for part in found
        if part.level == 2 and _NUMBERED_PART.match(part.text)
        for item in _omitted(part, found, cited, lines)
    ]
    line = DESIGN_OMITTED.format(parts=", ".join(omitted)) if omitted else DESIGN_COVERED
    return f"{line}\n"


def _omitted(
    heading: Heading, found: Sequence[Heading], cited: Set[int], lines: Sequence[bytes]
) -> Iterator[str]:
    """What no citation reaches at `heading` or under it, in document order."""
    if heading.line in cited:
        return
    if not cited.intersection(range(heading.line + 1, heading.end)):
        yield f"{_ITEM_PREFIX}{heading.text}"
        return
    children = _directly_under(heading, found)
    # The raw lines, not the unfenced ones: a fenced block above the first sub-heading is text.
    if any(line.strip() for line in lines[heading.line + 1:children[0].line]):
        yield OWN_TEXT_OMITTED.format(heading=heading.text)
    for child in children:
        yield from _omitted(child, found, cited, lines)


def _directly_under(heading: Heading, found: Sequence[Heading]) -> tuple[Heading, ...]:
    """The headings `heading`'s part holds that no other heading inside that part holds."""
    children: list[Heading] = []
    for other in found:
        if not heading.line < other.line < heading.end:
            continue
        if not children or other.line >= children[-1].end:
            children.append(other)
    return tuple(children)

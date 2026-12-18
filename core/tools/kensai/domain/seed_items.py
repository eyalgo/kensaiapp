"""The one grammar of a seed's checklist item, with its parser and its check.

A seed is one 根回し Nemawashi idea, and its station checklist is the route the PM walks. This module
states what an item of that checklist is. It is pure, and reads only the text it is handed.

Where items stand. An item stands only in the seed's route section: from the line after the first
heading line that begins `## Stations`, up to the next line that begins `## `, or to the end of the
text. A seed with no such heading holds no item. A line outside the route section is never part of
an item.

How an item starts. A box line starts an item: after any spaces or tabs, `- [`, exactly one
character, then `]`. An indented box line starts an item of its own, and is never part of the item
above it. A line that is not a box line, but begins, after any spaces or tabs, with `*`, `+` or `-`,
then one or more spaces or tabs, then `[`, one character and `]`, also starts an item, and that item
is malformed.

The tick. The character between the brackets is the item's tick. A space is open, `x` is ticked and
`~` is withdrawn. Any other character makes the item malformed.

How an item wraps. After its first line, an item runs on over each following line that begins with
a space or a tab and is not a box line. A blank line between two such lines belongs to the item.
Blank lines at its end do not. The item ends at the next line that starts an item, at a non-blank
line that begins in the first column, or at the end of the route section.

Name, clause and note. The item's first paragraph is the text after the `]` on its first line,
followed by its continuation lines up to its first blank line, each line trimmed and the lines joined
by single spaces. The paragraph splits at its first em dash `—` that has whitespace or the
paragraph's start before it, and whitespace or the paragraph's end after it. A line's end counts as
whitespace, so a dash that ends the first line splits the item the same way as a dash inside it. The
text before the dash, trimmed, is the item's name. The text after it, trimmed, is its clause. A first
paragraph with no such dash is all name, and the item has no clause. The item's lines after its
first blank line, as written, are its note.

The slug. The slug is read from the name. At the name's ends, a pair of bold markers `**`, a pair of
backticks and a leading item number are set aside, in any order and as often as they occur. An item
number is one or more digits, optionally followed by one lowercase letter or by `↳`, then a period
and whitespace, as in `1. `, `1a. ` or `4↳. `. When what is left is a slug in full, in the characters
`core/tools/journey_names.py` states for one, it is the item's slug. Otherwise the item has no slug,
and is not malformed for that.

Malformed. An item is malformed in these cases, and in no other:
  (a) its tick is not a space, `x` or `~`;
  (b) nothing but whitespace follows the `]` on its first line;
  (c) the character right after the `]` is neither a space nor a tab;
  (d) the dash its first paragraph splits at opens the paragraph, so the name is empty;
  (e) that dash has nothing after it, so the clause is empty;
  (f) its first line starts an item with a marker other than `- `.
An item with no dash is not malformed, because a bare slug is an item `shukuba-open` reads.

`parse_items` returns every item of a seed's text in the order of its first lines, and never fails
on a text. `check_items` returns the malformed ones. `with_box` returns an item's first line with
another character between its brackets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from kensai.domain.seed_item_text import slug_of, split_first_paragraph

__version__ = "1.1.0"

__all__ = ["Malformation", "SeedItem", "Tick", "check_items", "parse_items", "with_box"]

_ROUTE_HEADING = "## Stations"
_NEXT_HEADING = "## "
_BOX_LINE = re.compile(r"[ \t]*- \[(?P<box>.)\](?P<rest>.*)")
_OTHER_MARKER_LINE = re.compile(r"[ \t]*[-*+][ \t]+\[(?P<box>.)\](?P<rest>.*)")
_INDENTS = (" ", "\t")


class Tick(Enum):
    """What the character in an item's box says about it."""

    OPEN = " "
    TICKED = "x"
    WITHDRAWN = "~"


class Malformation(Enum):
    """One way an item is malformed, in the order the grammar lists them, (a) to (f)."""

    UNKNOWN_BOX = "a"
    NOTHING_AFTER_BOX = "b"
    NO_SPACE_AFTER_BOX = "c"
    NO_NAME = "d"
    NO_CLAUSE = "e"
    OTHER_MARKER = "f"


@dataclass(frozen=True)
class SeedItem:
    """One item of a seed's route section, as the grammar reads it."""

    line: int
    """The number of its first line in the seed, from 1."""
    lines: tuple[str, ...]
    """Its lines as written, blank lines inside it included and trailing ones not."""
    box: str
    """The character between its brackets."""
    tick: Tick | None
    """`None` exactly when the box holds a character the grammar does not read."""
    name: str
    slug: str | None
    clause: str | None
    """`None` when no dash splits the item, and empty when nothing follows the dash."""
    note: str | None
    """Its lines after its first blank line, as written."""
    malformations: tuple[Malformation, ...]
    """Every way it is malformed, in (a) to (f) order; empty when it is well-formed."""


def parse_items(text: str) -> list[SeedItem]:
    """Return every item of the seed `text`, in the order of their first lines."""
    return [_read_item(number, lines) for number, lines in _item_lines(text)]


def check_items(text: str) -> list[SeedItem]:
    """Return the malformed items of the seed `text`, in the order of their first lines."""
    return [item for item in parse_items(text) if item.malformations]


def with_box(item: SeedItem, box: str) -> str:
    """Return the item's first line with `box` between its brackets and every other character as
    written. Raises `ValueError` when `box` is not exactly one character."""
    if len(box) != 1:
        raise ValueError(f"a box holds exactly one character, not {box!r}")
    first = item.lines[0]
    # Every item's first line matches this pattern, because the match is what starts an item.
    at = _OTHER_MARKER_LINE.match(first).start("box")
    return first[:at] + box + first[at + 1 :]


def _route_section(text: str) -> list[tuple[int, str]]:
    """The numbered lines of the route section; none when the seed has no such heading."""
    # `str.splitlines` also breaks at a form feed and others, which would shift the numbers.
    numbered = enumerate(text.split("\n"), start=1)
    if not any(line.startswith(_ROUTE_HEADING) for _, line in numbered):
        return []
    section = []
    for number, line in numbered:
        if line.startswith(_NEXT_HEADING):
            break
        section.append((number, line))
    return section


def _item_lines(text: str) -> list[tuple[int, tuple[str, ...]]]:
    """Each item of the route section as the number of its first line and its lines."""
    items: list[tuple[int, list[str]]] = []
    current: list[str] | None = None
    blanks: list[str] = []
    for number, line in _route_section(text):
        if _OTHER_MARKER_LINE.match(line):
            current, blanks = [line], []
            items.append((number, current))
        elif not line.strip():
            blanks.append(line)
        elif current is not None and line.startswith(_INDENTS):
            current += [*blanks, line]
            blanks = []
        else:
            current, blanks = None, []
    return [(number, tuple(lines)) for number, lines in items]


def _read_item(number: int, lines: tuple[str, ...]) -> SeedItem:
    box_line = _BOX_LINE.match(lines[0])
    start = box_line or _OTHER_MARKER_LINE.match(lines[0])
    box = start["box"]
    # A carriage return before the newline ends the line; it is not text after the box.
    rest = start["rest"].removesuffix("\r")
    tick = next((tick for tick in Tick if tick.value == box), None)
    blank = next((at for at, line in enumerate(lines) if not line.strip()), len(lines))
    paragraph = " ".join(part.strip() for part in (rest, *lines[1:blank])).strip()
    name, clause = split_first_paragraph(paragraph)
    holds = {
        Malformation.UNKNOWN_BOX: tick is None,
        Malformation.NOTHING_AFTER_BOX: not rest.strip(),
        Malformation.NO_SPACE_AFTER_BOX: bool(rest) and not rest.startswith(_INDENTS),
        Malformation.NO_NAME: clause is not None and not name,
        Malformation.NO_CLAUSE: clause == "",
        Malformation.OTHER_MARKER: box_line is None,
    }
    return SeedItem(
        line=number,
        lines=lines,
        box=box,
        tick=tick,
        name=name,
        slug=slug_of(name),
        clause=clause,
        note="\n".join(lines[blank + 1 :]) if blank < len(lines) else None,
        malformations=tuple(case for case in Malformation if holds[case]),
    )

"""record_declarations.py — the one parser of a record's declared lines, and the table of the
fields those lines declare.

WHY THIS EXISTS
    The chain (`chain_development.DiskReader`) reads the declared lines of a closing marker, of a
    code-integrity or security report and of the other records a walk is decided on. This module
    is the one scan of them, and `FIELDS` is the one place each prefix is written, so no caller
    passes a bare prefix or chooses first-or-all for itself.

    A record is parsed once into an immutable `ParsedRecord`, and a caller asks it for a field.
    `FIELDS` states each field's prefix and how many of its lines are read (`Count`). A field's
    lines are read from anywhere in the record. QA's record is a file of declared lines too: its
    seven slots are rows here, `QA_RECORD_SLOTS` in the order its template lays them out, and a
    record takes one of two forms — a red record (`QA_RED_RECORD`) or a no-reach record
    (`QA_NO_REACH_RECORD`), each a sub-tuple of the slots.

HOW A LINE IS READ
    Both bodies the scan reads are markdown written by a model, and every place the skills name a
    declared line shows it inside backticks, so `**Integrity: pass**` is the natural way to write
    one. A walk was halted `missing-integrity` by exactly that, on work the step had just
    proved (a `walk`, 2026-09-17). A line is undressed before its prefix is matched:
    its surrounding whitespace is removed, then `*`, `_` and the backtick from both ends
    (`EMPHASIS`), then whitespace again. What counts as a value is not widened by an inch:
    `Integrity: Pass` and `Integrity: passed` still halt. A mention elsewhere in a line is not a
    declaration, because only the start of the undressed line is matched. A line comes back in both
    forms, `Line.raw` as written and `Line.text` undressed, and callers take a value from the
    undressed one.

WHAT IT IMPORTS
    No other tool. The chain imports it, and it imports nothing of the chain's.
"""

from __future__ import annotations

import types
from dataclasses import dataclass
from enum import Enum, auto

__version__ = "2.0.0"

EMPHASIS = "*_`"


class Count(Enum):
    """How many of a field's matching lines are read: the first in body order, or every one."""

    FIRST = auto()
    ALL = auto()


@dataclass(frozen=True)
class Field:
    """One declared field: what its lines start with, and how many of them are read."""

    name: str
    prefix: str
    count: Count


@dataclass(frozen=True)
class Line:
    """One line of a record: `raw` as written, `text` with its whitespace and emphasis removed."""

    raw: str
    text: str


LANGUAGE_RESOLUTION = Field("LANGUAGE_RESOLUTION", "Language resolution", Count.ALL)
DEFERRED = Field("DEFERRED", "Deferred:", Count.ALL)
RELANE_NOTE = Field("RELANE_NOTE", "- Task ", Count.ALL)
INTEGRITY = Field("INTEGRITY", "Integrity:", Count.FIRST)
SECURITY = Field("SECURITY", "Security:", Count.FIRST)
PUBLISHES_TEXT = Field("PUBLISHES_TEXT", "Publishes text:", Count.FIRST)
PLANNED_BY = Field("PLANNED_BY", "Planned by:", Count.FIRST)
REPAIR = Field("REPAIR", "Repair:", Count.FIRST)
LANE_CHECK = Field("LANE_CHECK", "Lane check:", Count.ALL)
NEEDS_A_PLAN = Field("NEEDS_A_PLAN", "Needs a plan:", Count.FIRST)

# QA's record: seven slots, each a declared line, in the order the record's template lays them out.
# A record carries either the red's `Red commit:` and `Scenario:` lines or one `No reach:` line.
QA_CHANGE = Field("QA_CHANGE", "Change:", Count.FIRST)
QA_WAY_IN = Field("QA_WAY_IN", "Way in:", Count.FIRST)
QA_BASE = Field("QA_BASE", "Base commit:", Count.FIRST)
QA_RED = Field("QA_RED", "Red commit:", Count.FIRST)
QA_SCENARIO = Field("QA_SCENARIO", "Scenario:", Count.ALL)
QA_NO_REACH = Field("QA_NO_REACH", "No reach:", Count.FIRST)
QA_REVIEW = Field("QA_REVIEW", "Review notes:", Count.FIRST)

QA_RECORD_SLOTS: tuple[Field, ...] = (
    QA_CHANGE, QA_WAY_IN, QA_BASE, QA_RED, QA_SCENARIO, QA_NO_REACH, QA_REVIEW,
)

# The slots each form of the record carries, in the table's order.
QA_RED_RECORD: tuple[Field, ...] = (
    QA_CHANGE, QA_WAY_IN, QA_BASE, QA_RED, QA_SCENARIO, QA_REVIEW,
)
QA_NO_REACH_RECORD: tuple[Field, ...] = (
    QA_CHANGE, QA_WAY_IN, QA_BASE, QA_NO_REACH, QA_REVIEW,
)

FIELDS: tuple[Field, ...] = (
    LANGUAGE_RESOLUTION, DEFERRED, RELANE_NOTE, INTEGRITY, SECURITY, PUBLISHES_TEXT, PLANNED_BY,
    REPAIR, LANE_CHECK, NEEDS_A_PLAN, *QA_RECORD_SLOTS,
)

BY_PREFIX = types.MappingProxyType({field.prefix: field for field in FIELDS})


@dataclass(frozen=True)
class ParsedRecord:
    """A record's lines, parsed once. `read` and `one` query it by field."""

    lines: tuple[Line, ...]

    def read(self, field: Field) -> tuple[Line, ...]:
        """The lines `field` declares, in body order: those whose undressed text starts with its
        prefix, the first only for a `FIRST` field and every one for an `ALL`."""
        found = (line for line in self.lines if line.text.startswith(field.prefix))
        if field.count is Count.FIRST:
            return tuple(line for _, line in zip(range(1), found))
        return tuple(found)

    def one(self, field: Field) -> Line | None:
        """The one line of a `FIRST` field, or `None` when the record declares none. Asked of an
        `ALL` field it raises `ValueError`: such a field has no single line to give."""
        if field.count is not Count.FIRST:
            raise ValueError(f"{field.name} is read in full, so it has no single line: use read()")
        found = self.read(field)
        return found[0] if found else None


def parse(body: str) -> ParsedRecord:
    """Parse `body` once into its lines, each undressed as `Line.text`."""
    return ParsedRecord(tuple(
        Line(raw, raw.strip().strip(EMPHASIS).strip()) for raw in body.splitlines()))

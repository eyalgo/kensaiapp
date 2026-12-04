"""The lines security reports leave for the PM, and where acceptance records put each one.

A left line is one item under a report's `## Left for the PM` heading, named by its report's path
and the number of the report's line it begins on. A record covers the one left line its `report`
and `line` name, whatever the line says. This module cuts a report's left lines, decides each
one's state on the date it is handed, and renders the register's two sections about them.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from kensai.domain.acceptance_record import AcceptanceRecord, RecordJudgement

_HEADING = "## Left for the PM"
_SECTION_ENDS = ("# ", "## ")
_NOTHING_LEFT = "none"
_NOT_TAKEN_HEADING = "## Acceptance records not taken"
_NOTHING_LISTED = "none"
_NAMES_NO_LINE = "names no line the commit leaves"
# A line break, which would add a line to the register, or a byte of a path that is not UTF-8,
# which `surrogateescape` keeps as a lone surrogate and which UTF-8 text cannot hold.
_UNPRINTABLE_IN_A_PATH = re.compile("[\r\n\udc80-\udcff]")
_REPLACEMENT = "�"


@dataclass(frozen=True)
class LeftLine:
    """One left line of one report."""

    number: int
    """The report's line it begins on, counted from 1, lines being cut at line feeds."""
    text: str
    """Its lines joined, every run of whitespace as one space."""


class UnreadableRecord(str, Enum):
    """Why a record's bytes could not be read from the commit, in the register's words."""

    SYMBOLIC_LINK = "a symbolic link"
    SUBMODULE = "a submodule"


@dataclass(frozen=True)
class GatheredRecord:
    """One file at the records' home of a commit."""

    path: str
    """From the repository's top level, as the `Git` listing keys it."""
    judgement: RecordJudgement | None
    """What its bytes amount to; `None` exactly when `unreadable` is set."""
    unreadable: UnreadableRecord | None


class _State(Enum):
    ACCEPTED = "accepted"
    LAPSED = "lapsed"
    NOT_ACCEPTED = "not accepted"


@dataclass(frozen=True)
class _Covering:
    """A taken record and the path it sits at."""

    path: str
    record: AcceptanceRecord


@dataclass(frozen=True)
class _Standing:
    """Where one left line stands, and the record named beside it when one covers it."""

    state: _State
    named: _Covering | None


def left_lines(text: str) -> tuple[LeftLine, ...]:
    """Return the left lines of one report's text, in file order, from every such section."""
    found: list[LeftLine] = []
    section: list[tuple[int, list[str]]] | None = None
    for number, line in enumerate(text.split("\n"), start=1):
        if line.rstrip() == _HEADING:
            found.extend(_closed(section))
            section = []
        elif line.startswith(_SECTION_ENDS):
            found.extend(_closed(section))
            section = None
        elif section is not None and line.strip():
            if line[0].isspace() and section:
                section[-1][1].append(line)
            else:
                section.append((number, [line]))
    found.extend(_closed(section))
    return tuple(found)


def printable_path(path: str) -> str:
    """Return `path` with each line break, and each byte that is not UTF-8, as U+FFFD."""
    return _UNPRINTABLE_IN_A_PATH.sub(_REPLACEMENT, path)


def left_for_the_pm_blocks(
    judged_on: date,
    reports: Sequence[tuple[str, Sequence[LeftLine]]],
    records: Sequence[GatheredRecord],
) -> list[list[str]]:
    """Return the blocks of the register's two sections about left lines, each a list of lines.

    `reports` pairs each report's path with its left lines. Reports and records are listed in the
    order handed in.
    """
    coverings = _coverings(records)
    entries: list[str] = []
    counts = dict.fromkeys(_State, 0)
    used: set[str] = set()
    for path, lines in reports:
        for left in lines:
            covering = coverings.get((path, left.number), [])
            used.update(item.path for item in covering)
            standing = _standing(covering, judged_on)
            counts[standing.state] += 1
            entries.extend(
                [f"- `{printable_path(path)}` line {left.number} — {_worded(standing)}",
                 f"  > {left.text}"]
            )
    not_taken = [
        f"- `{printable_path(record.path)}` — {reason}"
        for record in records
        if (reason := _reason_not_taken(record, used)) is not None
    ]
    summary = [
        f"Judged on: {judged_on.isoformat()} — the committer date of the commit read, in UTC",
        f"Lines: {sum(counts.values())} left, {counts[_State.ACCEPTED]} accepted, "
        f"{counts[_State.LAPSED]} lapsed, {counts[_State.NOT_ACCEPTED]} not accepted",
        f"Acceptance records: {len(records)} read, {len(not_taken)} not taken",
    ]
    return [
        [_HEADING],
        summary,
        entries or [_NOTHING_LISTED],
        [_NOT_TAKEN_HEADING],
        not_taken or [_NOTHING_LISTED],
    ]


def _closed(section: list[tuple[int, list[str]]] | None) -> list[LeftLine]:
    """The left lines of a section that has ended; none when its only line reads `none`."""
    if not section:
        return []
    lines = [line for _, item in section for line in item]
    if len(lines) == 1 and lines[0].strip().lower() == _NOTHING_LEFT:
        return []
    return [LeftLine(number, _collapsed(" ".join(item))) for number, item in section]


def _collapsed(text: str) -> str:
    """`text` with every run of whitespace, line breaks of any kind included, as one space."""
    return " ".join(text.split())


def _coverings(records: Sequence[GatheredRecord]) -> dict[tuple[str, int], list[_Covering]]:
    """The taken records, by the report path and line number each names."""
    coverings: dict[tuple[str, int], list[_Covering]] = {}
    for gathered in records:
        record = gathered.judgement.record if gathered.judgement else None
        if record is not None:
            key = (record.report, record.line)
            coverings.setdefault(key, []).append(_Covering(gathered.path, record))
    return coverings


def _standing(covering: Sequence[_Covering], judged_on: date) -> _Standing:
    if not covering:
        return _Standing(_State.NOT_ACCEPTED, None)
    # The record with the latest `until` is in force whenever any of them is, so it alone
    # decides the state and is the one named for it.
    named = min(covering, key=_precedence)
    state = _State.ACCEPTED if judged_on <= named.record.until else _State.LAPSED
    return _Standing(state, named)


def _precedence(covering: _Covering) -> tuple[int, bytes]:
    """The order records are named in: the latest `until`, then the path first by its bytes."""
    return -covering.record.until.toordinal(), covering.path.encode("utf-8", "surrogateescape")


def _worded(standing: _Standing) -> str:
    if standing.named is None:
        return standing.state.value
    record = standing.named.record
    accepted = f"accepted by {_collapsed(record.who)} on {record.when.isoformat()}"
    until = record.until.isoformat()
    what = (
        f"{accepted}, until {until}"
        if standing.state is _State.ACCEPTED
        else f"lapsed after {until}, {accepted}"
    )
    return f"{what} — `{printable_path(standing.named.path)}`"


def _reason_not_taken(gathered: GatheredRecord, used: set[str]) -> str | None:
    """Why `gathered` covers no left line, or `None` when its path is among those that do."""
    if gathered.judgement is None:
        return gathered.unreadable.value
    if gathered.judgement.not_a_record is not None:
        return gathered.judgement.not_a_record.value
    if gathered.judgement.refusals:
        return "; ".join(gathered.judgement.refusals)
    return None if gathered.path in used else _NAMES_NO_LINE

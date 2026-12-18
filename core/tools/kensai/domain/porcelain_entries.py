"""Reading `git status --porcelain=v1 -z` records and judging which of them a checkout may not hold.

WHY THIS EXISTS: the delivery tool judged a primary checkout by these records, and the pieces sat
in a file over its size budget. They are lifted out unchanged so that file can shrink before the
command it runs is renamed. The tool imports each name back.

Pure: it reads only the text it is handed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Cause(str, Enum):
    STAGED = "staged"
    COLLISION = "collides with a path the merge writes"


@dataclass(frozen=True)
class Entry:
    """One porcelain record: its two status columns, its path and a rename/copy source."""
    status: str
    path: str
    source: str | None = None


def parse_entries(raw: str) -> list[Entry]:
    """Read `git status --porcelain=v1 -z` records from unstripped output."""
    fields = raw.split("\0")
    entries, index = [], 0
    while index < len(fields) and fields[index]:
        record = fields[index]
        status, path = record[:2], record[3:]
        index += 1
        source = None
        if "R" in status or "C" in status:
            source = fields[index]
            index += 1
        entries.append(Entry(status, path, source))
    return entries


def _collides(first: str, second: str) -> bool:
    return first == second or first.startswith(second + "/") or second.startswith(first + "/")


def refusing_entries(entries: list[Entry], merge_paths: set[str]) -> list[tuple[Entry, Cause]]:
    """The entries a primary checkout may not hold: staged, or colliding with a merge path."""
    refusing = []
    for entry in entries:
        if entry.status[0] not in " ?":
            refusing.append((entry, Cause.STAGED))
        elif any(_collides(path, written) for path in (entry.path, entry.source) if path
                 for written in merge_paths):
            refusing.append((entry, Cause.COLLISION))
    return refusing


def _describe(entry: Entry, cause: Cause) -> str:
    name = f"{entry.source} -> {entry.path}" if entry.source else entry.path
    return f"`{name}` ({cause.value})"

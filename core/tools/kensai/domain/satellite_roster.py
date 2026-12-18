"""Reads the rows of a satellites roster's text, each with the kind its section gives it."""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["RosterRow", "roster_rows"]

# The roster's section heading -> the `--skills-mode` that section's rows were spawned with.
# `satellites.md` § The two kinds states the pair; this maps the headings that carry them.
_KIND_BY_HEADING = (("consumer", "consumer"), ("producer", "producer"))

_HEADING = re.compile(r"^##\s+(?P<text>.+?)\s*$")

# A roster row: `| `name` | /abs/path |`. The name is backticked in every row of both tables;
# requiring the backticks is what keeps the preamble's kinds table — whose first column is a bare
# word — from being read as two satellites called `consumer` and `producer`.
_ROW = re.compile(r"^\|\s*`(?P<name>[^`]+)`\s*\|\s*`?(?P<path>[^`|]+?)`?\s*\|\s*$")


@dataclass(frozen=True)
class RosterRow:
    """One row of the roster, its path as written: a leading `~` is not expanded."""

    name: str
    path_text: str
    kind: str


def roster_rows(text: str) -> list[RosterRow]:
    """Every row under a consumer or producer heading of `text`, in the order it is listed."""
    rows: list[RosterRow] = []
    kind: str | None = None
    for line in text.splitlines():
        heading = _HEADING.match(line)
        if heading:
            lowered = heading.group("text").lower()
            kind = next((k for token, k in _KIND_BY_HEADING if token in lowered), None)
            continue
        if kind is None:
            continue
        row = _ROW.match(line)
        if row:
            rows.append(RosterRow(row.group("name"), row.group("path").strip(), kind))
    return rows

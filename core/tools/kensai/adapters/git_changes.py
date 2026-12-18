"""Reads the listing `git diff-tree --stdin --always -z --raw --numstat` prints.

For each commit git prints its id, then one raw record for each file, then one line count for each
file. A raw record is `:<modes and ids> <status>` and its path. A line count holds its path after
the second tab, and leaves it empty for a rename, whose old and new paths follow as records of
their own. A rename's raw record is followed by both paths too.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from kensai.ports.git import FileChange

__all__ = ["changes_by_commit"]

_ADDED = "A"
_RENAMED = "R"
# git writes `-` in place of both counts of a binary file.
_LINE_COUNT = re.compile(r"(?P<added>-|\d+)\t(?P<removed>-|\d+)\t(?P<path>.*)", re.DOTALL)


def changes_by_commit(records: Sequence[str]) -> dict[str, list[FileChange]]:
    """Each commit's files, in git's order, from the NUL-separated `records` git printed."""
    changes: dict[str, list[FileChange]] = {}
    new_paths: set[str] = set()
    commit = ""
    remaining = iter(records)
    for record in remaining:
        if record.startswith(":"):
            status = record.rpartition(" ")[2]
            path = _path_after(remaining, is_rename=status.startswith(_RENAMED))
            if status == _ADDED:
                new_paths.add(path)
        elif count := _LINE_COUNT.fullmatch(record):
            path = count["path"] or _path_after(remaining, is_rename=True)
            added, removed = (_lines(count[name]) for name in ("added", "removed"))
            changes[commit].append(FileChange(path, path in new_paths, added, removed))
        else:
            commit = record
            changes[commit] = []
            new_paths.clear()
    return changes


def _path_after(remaining: Iterator[str], *, is_rename: bool) -> str:
    """The path the next records give; a rename gives its old path first, and the new one counts."""
    if is_rename:
        next(remaining)
    return next(remaining)


def _lines(count: str) -> int:
    return 0 if count == "-" else int(count)

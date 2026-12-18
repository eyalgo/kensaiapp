"""Which deleted and added paths of a branch are one moved file, read from what the two hold.

Git pairs a rename only while the two sides stay alike enough, so a file moved and then grown past
that is listed as a deletion and an addition. Pure: it is handed both sides' texts and reaches
nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class DeletedFile:
    """A deleted path's whole text at the merge base, and the index of its marker line there,
    counted from 0 over `text.split("\\n")`."""

    text: str
    marker_line: int


def moved_files(deleted: Mapping[str, DeletedFile], added: Mapping[str, str]) -> dict[str, str]:
    """`{new path: old path}` for the pairs that are one moved file.

    The old side is the deleted text's lines without its marker line, and at least one of them is
    non-blank. The new side holds each of them, unchanged and in order, among any number of other
    lines. A pair counts only when each side meets the other alone: contents that name more than
    one old path, or more than one new one, name none.
    """
    new_sides = {path: _lines(text) for path, text in added.items()}
    new_paths_met: dict[str, list[str]] = {}
    old_paths_met: dict[str, list[str]] = {}
    for old_path, old_file in deleted.items():
        old_side = _lines_besides_marker(old_file)
        if not any(line.strip() for line in old_side):
            continue
        for new_path, new_side in new_sides.items():
            if _holds_in_order(new_side, old_side):
                new_paths_met.setdefault(old_path, []).append(new_path)
                old_paths_met.setdefault(new_path, []).append(old_path)
    return {
        new_path: old_paths[0]
        for new_path, old_paths in old_paths_met.items()
        if len(old_paths) == 1 and len(new_paths_met[old_paths[0]]) == 1
    }


def _lines(text: str) -> list[str]:
    """The lines of `text`: the empty element after a final newline is not one."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def _lines_besides_marker(deleted: DeletedFile) -> list[str]:
    lines = _lines(deleted.text)
    del lines[deleted.marker_line]
    return lines


def _holds_in_order(lines: Sequence[str], wanted: Sequence[str]) -> bool:
    """Whether every line of `wanted` appears in `lines`, in order."""
    # Each `in` consumes the iterator up to its match, so one pass serves every wanted line and a
    # repeated line needs a copy of its own. Linear, so no size bound is needed.
    unread = iter(lines)
    return all(line in unread for line in wanted)

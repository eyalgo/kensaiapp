"""Finds the lines a parent line's indented block holds."""

from __future__ import annotations

__all__ = ["indented_children"]


def _indent_width(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _is_blank(line: str) -> bool:
    return line.strip() == ""


def indented_children(lines: list[str], parent_index: int) -> list[int]:
    """The indexes of the lines below the parent that its block holds: everything up to the
    first non-blank line indented no further than the parent."""
    parent_width = _indent_width(lines[parent_index])
    children: list[int] = []
    for index in range(parent_index + 1, len(lines)):
        line = lines[index]
        if not _is_blank(line) and _indent_width(line) <= parent_width:
            break
        children.append(index)
    return children

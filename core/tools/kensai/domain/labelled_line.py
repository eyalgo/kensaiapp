"""Reads the value of a labelled line, read past its indent, list dash or backticks."""

from __future__ import annotations

__all__ = ["bare_line", "labelled_value"]


def bare_line(line: str) -> str:
    """A line read past any indent, a list dash, and any backticks around it."""
    bare = line.strip()
    if bare.startswith("- "):
        bare = bare[2:]
    return bare.strip().strip("`").strip()


def labelled_value(lines: list[str], label: str) -> str | None:
    """The value of the first of `lines` that carries `label`, or `None`."""
    for line in lines:
        bare = bare_line(line)
        if bare.startswith(label):
            return bare[len(label):].strip().strip("`").strip()
    return None

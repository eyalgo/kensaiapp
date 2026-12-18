"""Writes each refused item as the one line a refused commit is told."""

from __future__ import annotations

from collections.abc import Sequence

from kensai.domain.seed_item_judgment import RefusedItem
from kensai.domain.seed_items import Malformation

__version__ = "1.0.0"

__all__ = ["printable", "refusal_lines"]

_REASONS = {
    Malformation.UNKNOWN_BOX: "the box is [{box}], and the grammar reads only [ ], [x] and [~]",
    Malformation.NOTHING_AFTER_BOX: "nothing follows the box",
    Malformation.NO_SPACE_AFTER_BOX: "no space or tab follows the box",
    Malformation.NO_NAME: "no name stands before the dash",
    Malformation.NO_CLAUSE: "no clause follows the dash",
    Malformation.OTHER_MARKER: 'the box follows a marker other than "- ", one dash and one space',
}
_UNREADABLE = (
    'shukuba-open cannot read this item, and a first line it reads is "- [ ] <slug> — <clause>" '
    "with the clause starting on that line"
)
_CONTROL_CHARACTERS = {code: f"\\x{code:02x}" for code in (*range(0x20), 0x7F)}


def refusal_lines(refused: Sequence[tuple[str, RefusedItem]]) -> list[str]:
    """Return one `<seed path>:<line>: <reason>` line for each refused item.

    The seeds come in the byte order of their paths, and each seed's items in the order of their
    first lines.
    """
    ordered = sorted(
        refused, key=lambda each: (each[0].encode("utf-8", "surrogateescape"), each[1].line)
    )
    return [f"{printable(path)}:{item.line}: {_reason(item)}" for path, item in ordered]


def printable(text: str) -> str:
    """Return `text` with each control character written as `\\xNN`, so it stays on one line."""
    return text.translate(_CONTROL_CHARACTERS)


def _reason(item: RefusedItem) -> str:
    causes = [_REASONS[case].format(box=printable(item.box)) for case in item.malformations]
    if item.unreadable_by_open:
        causes.append(_UNREADABLE)
    return "; ".join(causes)

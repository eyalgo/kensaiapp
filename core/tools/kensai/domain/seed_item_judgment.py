"""Decides which items of one committed seed the commit refuses.

It reads texts only: the seed as the commit records it, the same seed as each base of the commit
holds it, and the setup templates a seed is stamped from.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from journey_names import SLUG
from kensai.domain.seed_items import Malformation, SeedItem, Tick, parse_items

__version__ = "1.0.0"

__all__ = ["RefusedItem", "StampedItems", "judge_seed", "stamped_items"]

_PLACEHOLDER = re.compile(r"<[^<>]*>")
_TEMPLATE_BOX = re.compile(r"(?P<marker>[^\[]*)\[[ x]\](?P<rest>.*)")
_EITHER_BOX = r"\[[ x]\]"
# The first line `shukuba-open`'s `open.py` takes a station slug from. It reads a narrower form
# than the grammar, so an item the grammar accepts can still halt a walk.
_OPEN_CAN_READ = re.compile(rf"[ \t]*- \[[ x]\][ \t]+`?(?:{SLUG})`?(?:\s+—\s+\S.*|\s*)")


@dataclass(frozen=True)
class RefusedItem:
    """One item the commit refuses, with every reason it is refused for."""

    line: int
    box: str
    malformations: tuple[Malformation, ...]
    unreadable_by_open: bool


@dataclass(frozen=True)
class StampedItems:
    """The items of the setup templates, each as one pattern for each of its lines."""

    patterns: tuple[tuple[re.Pattern[str], ...], ...]

    def holds(self, lines: tuple[str, ...]) -> bool:
        """Whether `lines` are, line for line, one template item with its placeholders filled."""
        return any(
            len(item) == len(lines) and all(map(re.Pattern.fullmatch, item, lines))
            for item in self.patterns
        )


def stamped_items(template_texts: Sequence[str]) -> StampedItems:
    """Return the items a seed stamped from one of `template_texts` may hold."""
    return StampedItems(
        tuple(
            (_first_line_pattern(item.lines[0]), *map(_line_pattern, item.lines[1:]))
            for text in template_texts
            for item in parse_items(text)
        )
    )


def judge_seed(
    text: str, counterparts: Sequence[str], stamped: StampedItems
) -> list[RefusedItem]:
    """Return the items of the seed `text` that are refused, in the order of their first lines.

    `counterparts` are the texts the same seed has in the commit's bases. An item one of them
    already holds is not judged; with none, every item is added.
    """
    on_disk = {item.lines for other in counterparts for item in parse_items(other)}
    refused = []
    for item in parse_items(text):
        if _is_on_disk(item, on_disk) or stamped.holds(item.lines):
            continue
        unreadable = not _open_can_read(item.lines[0])
        if item.malformations or unreadable:
            refused.append(RefusedItem(item.line, item.box, item.malformations, unreadable))
    return refused


def _is_on_disk(item: SeedItem, on_disk: set[tuple[str, ...]]) -> bool:
    """Whether a base holds the item as written, or still open where the commit ticks it."""
    if item.lines in on_disk:
        return True
    if item.tick is not Tick.TICKED:
        return False
    still_open = item.lines[0].replace("[x]", "[ ]", 1)
    return (still_open, *item.lines[1:]) in on_disk


def _open_can_read(first_line: str) -> bool:
    # `open.py` splits with `str.splitlines`, which breaks at more than the newline.
    return _OPEN_CAN_READ.fullmatch(first_line.splitlines()[0]) is not None


def _first_line_pattern(line: str) -> re.Pattern[str]:
    box = _TEMPLATE_BOX.fullmatch(line)
    if box is None:
        return _line_pattern(line)
    return re.compile(
        _line_pattern(box["marker"]).pattern + _EITHER_BOX + _line_pattern(box["rest"]).pattern
    )


def _line_pattern(line: str) -> re.Pattern[str]:
    return re.compile(".*".join(map(re.escape, _PLACEHOLDER.split(line))))

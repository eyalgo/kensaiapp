"""What an item's first paragraph says: its name, its clause and its slug.

The grammar these serve is stated in `kensai.domain.seed_items`, their only caller.
"""

from __future__ import annotations

import re

from journey_names import SLUG

__version__ = "1.0.0"

__all__ = ["slug_of", "split_first_paragraph"]

# An em dash with whitespace, or an end of the paragraph, on each side.
_SPLITTING_DASH = re.compile(r"(?<!\S)—(?!\S)")
_ITEM_NUMBER = re.compile(r"[0-9]+[a-z↳]?\.\s+")
_PAIRS = ("**", "`")


def split_first_paragraph(paragraph: str) -> tuple[str, str | None]:
    """Return the name and the clause of `paragraph`.

    The clause is `None` when no dash splits the paragraph, and empty when nothing follows one.
    """
    dash = _SPLITTING_DASH.search(paragraph)
    if dash is None:
        return paragraph.strip(), None
    return paragraph[: dash.start()].strip(), paragraph[dash.end() :].strip()


def slug_of(name: str) -> str | None:
    """Return the slug `name` holds once its wrappers are set aside, else `None`."""
    while (inner := _without_one_wrapper(name)) != name:
        name = inner
    return name if re.fullmatch(SLUG, name) else None


def _without_one_wrapper(name: str) -> str:
    for mark in _PAIRS:
        if len(name) >= 2 * len(mark) and name.startswith(mark) and name.endswith(mark):
            return name[len(mark) : -len(mark)]
    number = _ITEM_NUMBER.match(name)
    return name[number.end() :] if number else name

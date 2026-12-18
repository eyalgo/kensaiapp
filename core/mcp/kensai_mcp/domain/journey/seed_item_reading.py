"""How a seed's items are read, as the journey server asks for them.

An item is one entry of a seed's route section, and the item grammar owns what an item is. The
server does not read items itself. It asks for the grammar's reading through `SeedItems`, declared
below beside the record it returns. `ProgramSeedItems` in adapters/journey.py runs the program that
holds the grammar, and `JourneyReader` turns the reading into stations. This module knows nothing
of stations, seeds or the program. It uses Python's standard library alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ItemTick(Enum):
    """The tick of an item, by the string the program writes for it."""

    OPEN = "open"
    TICKED = "ticked"
    WITHDRAWN = "withdrawn"


@dataclass(frozen=True)
class SeedItemReading:
    """One item as the grammar reads it: its tick, if any, its name and its slug, if any."""

    tick: ItemTick | None
    name: str
    slug: str | None


class SeedItemsUnreadable(OSError):
    """The grammar's reading of a text could not be had."""


class SeedItems:
    """The abstraction that returns the grammar's reading of a seed's text."""

    def read(self, text: str) -> tuple[SeedItemReading, ...]:
        """Return every item of `text`, in the order of its first lines, as the grammar reads it.

        Raises `SeedItemsUnreadable` when that reading cannot be had.
        """
        raise NotImplementedError

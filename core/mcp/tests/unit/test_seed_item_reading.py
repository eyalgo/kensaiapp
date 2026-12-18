"""Tests for the item reading's contract, the abstraction and the records it returns.

Every test here is in process and holds no logic of its own to run: the contract is declarations.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from kensai_mcp.domain.journey.seed_item_reading import (
    ItemTick,
    SeedItemReading,
    SeedItems,
    SeedItemsUnreadable,
)


def test_the_abstraction_raises_not_implemented_when_read():
    with pytest.raises(NotImplementedError):
        SeedItems().read("")


def test_an_unreadable_reading_is_an_os_error():
    assert issubclass(SeedItemsUnreadable, OSError)


def test_a_reading_is_frozen():
    reading = SeedItemReading(tick=ItemTick.OPEN, name="a", slug=None)

    with pytest.raises(FrozenInstanceError):
        reading.name = "b"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("wire", "member"),
    [("open", ItemTick.OPEN), ("ticked", ItemTick.TICKED), ("withdrawn", ItemTick.WITHDRAWN)],
)
def test_the_ticks_values_are_the_wire_strings(wire, member):
    assert ItemTick(wire) is member

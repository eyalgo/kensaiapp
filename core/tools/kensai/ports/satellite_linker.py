"""The satellite linker port — what the satellites checker asks of the linker.

`SatelliteLinker` is a plain class: the real adapter subclasses it. A refusal the linker raises
goes out unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from link_satellite import Report, SeatLink

__all__ = ["SatelliteLinker"]


class SatelliteLinker:
    def check(self, satellite: Path, host: Path, kind: str) -> Report:
        """The linker's report for one satellite of `kind`, in check mode: nothing is written."""
        raise NotImplementedError

    def seat_links(self, host: Path) -> tuple[SeatLink, ...]:
        """The seat links a consumer of `host` is owed."""
        raise NotImplementedError

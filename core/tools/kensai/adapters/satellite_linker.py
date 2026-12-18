"""The real linker's `SatelliteLinker` — the one module under `kensai/` that serves the port."""

from __future__ import annotations

from pathlib import Path

import link_satellite
from kensai.ports.satellite_linker import SatelliteLinker

__all__ = ["LinkSatelliteLinker"]


class LinkSatelliteLinker(SatelliteLinker):
    """The satellites checker's questions, asked of `link_satellite`."""

    def check(self, satellite: Path, host: Path, kind: str) -> link_satellite.Report:
        return link_satellite.link_satellite(satellite, host, skills_mode=kind, check=True)

    def seat_links(self, host: Path) -> tuple[link_satellite.SeatLink, ...]:
        return link_satellite.seat_links(host)

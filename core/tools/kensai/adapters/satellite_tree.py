"""The disk's `SatelliteTree` — the one module under `kensai/` that serves the port."""

from __future__ import annotations

import os
from pathlib import Path

from kensai.ports.satellite_tree import SatelliteTree

__all__ = ["DiskSatelliteTree"]


class DiskSatelliteTree(SatelliteTree):
    """The satellites checker's reads, off the real disk."""

    def is_link(self, path: Path) -> bool:
        return path.is_symlink()

    def is_directory(self, path: Path) -> bool:
        return path.is_dir()

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def is_present(self, path: Path) -> bool:
        return path.exists(follow_symlinks=False)

    def names(self, directory: Path) -> list[str]:
        return [entry.name for entry in directory.iterdir()]

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def resolved(self, path: Path) -> Path:
        return path.resolve()

    def home_expanded(self, path_text: str) -> Path:
        return Path(os.path.expanduser(path_text))

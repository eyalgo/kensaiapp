"""The disk's `ReferentTree` — the one module under `kensai/` that serves the directional check's
reads and the copy declaration's path resolution.

Python's default newline handling stays on in `read_text`: `\\r\\n` and `\\r` come back as `\\n`.
That is what `MarkerFiles.read_text` does, and `DiskFileSystem` is not the model because
it switches the translation off.
"""

from __future__ import annotations

from pathlib import Path

from kensai.ports.referent_tree import ReferentTree

__all__ = ["DiskReferentTree"]


class DiskReferentTree(ReferentTree):
    """The directional check's reads, off the real disk."""

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def is_directory(self, path: Path) -> bool:
        return path.is_dir()

    def names(self, directory: Path) -> list[str]:
        return [entry.name for entry in directory.iterdir()]

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def resolved(self, path: Path) -> Path:
        return path.resolve()

"""The disk's `MarkerFiles` — the one module under `kensai/` that serves the marker code's disk.

Python's default newline handling stays on in `read_text`: `\\r\\n` and `\\r` come back as `\\n`.
`DiskFileSystem` switches the translation off, so it is not the model. The write goes to the path
itself: a write to a new file renamed over the old one would replace a link and lose the mode.
"""

from __future__ import annotations

from pathlib import Path

from kensai.ports.marker_files import MarkerFiles

__all__ = ["DiskMarkerFiles"]


class DiskMarkerFiles(MarkerFiles):
    """The marker code's reads and writes, on the real disk."""

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def write_text(self, path: Path, text: str) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def exists(self, path: Path) -> bool:
        return path.exists()

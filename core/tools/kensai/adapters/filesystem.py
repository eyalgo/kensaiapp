"""The real filesystem — reads and writes the machine's disk.

This is the one module under `kensai/` that touches the disk through `pathlib` for the port;
everything else is handed a `FileSystem`. Text is stored as UTF-8 with no byte-order mark and read
back with no line-ending translation, so a file holds exactly the characters written to it.
"""

from __future__ import annotations

from pathlib import Path

from kensai.ports.filesystem import FileSystem

__all__ = ["DiskFileSystem"]

# `newline=""` turns off Python's default translation of CR LF and CR to LF on read, and of LF to
# the platform's separator on write; plain "utf-8" never adds a byte-order mark.
_ENCODING = "utf-8"
_NO_TRANSLATION = ""


class DiskFileSystem(FileSystem):
    def read(self, path: Path) -> str:
        return path.read_text(encoding=_ENCODING, newline=_NO_TRANSLATION)

    def write(self, path: Path, text: str) -> None:
        path.write_text(text, encoding=_ENCODING, newline=_NO_TRANSLATION)

    def append(self, path: Path, text: str) -> None:
        with path.open("a", encoding=_ENCODING, newline=_NO_TRANSLATION) as handle:
            handle.write(text)

    def create_exclusive(self, path: Path, text: str) -> None:
        with path.open("x", encoding=_ENCODING, newline=_NO_TRANSLATION) as handle:
            handle.write(text)

    def list(self, path: Path) -> list[Path]:
        return sorted(path.iterdir(), key=lambda entry: entry.name)

    def exists(self, path: Path) -> bool:
        return path.exists()

    def make_directories(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)

    def remove(self, path: Path) -> None:
        path.unlink()

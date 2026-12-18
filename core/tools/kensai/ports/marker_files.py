"""The marker files port — what the marker code reads and writes on the disk.

`MarkerFiles` is a plain class: the real adapter subclasses it. A path may be relative, because
`--repo` and the paths of `markers` may be, and is then read from the working directory.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["MarkerFiles"]


class MarkerFiles:
    def read_text(self, path: Path) -> str:
        """The file's whole text as UTF-8, a link followed, `\\r\\n` and `\\r` read as `\\n`.

        Raises `OSError` for a path that is absent, a folder or cannot be opened, and
        `UnicodeDecodeError` for bytes that are not UTF-8.
        """
        raise NotImplementedError

    def write_text(self, path: Path, text: str) -> None:
        """Replace the file's content with `text` as UTF-8, with the line endings `text` has.

        A link is followed and stays a link. A file already there keeps its mode.
        """
        raise NotImplementedError

    def is_file(self, path: Path) -> bool:
        """A file is at `path`, a link followed, so a dangling link is `False`. Never raises."""
        raise NotImplementedError

    def exists(self, path: Path) -> bool:
        """Something is at `path`, a link followed, so a dangling link is `False`. Never raises."""
        raise NotImplementedError

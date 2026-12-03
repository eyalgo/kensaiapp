"""The filesystem port — read, write and list text files, and make and remove them.

`FileSystem` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it. Nothing here reaches the machine, so a unit that is handed a
filesystem imports no `open` and calls no `Path` read or write.

Every path is an absolute `pathlib.Path` whose existing ancestors are all directories, and every
text is a `str` that encodes as UTF-8. A file holds exactly the text written to it: no line ending
is turned into another. Each failure is the exception Python's own file call raises for the case.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["FileSystem"]


class FileSystem:
    def read(self, path: Path) -> str:
        """The whole text of the file at `path`, every character as it was written.

        Nothing at `path` raises `FileNotFoundError`; a directory there raises `IsADirectoryError`.
        """
        raise NotImplementedError

    def write(self, path: Path, text: str) -> None:
        """Make the file at `path` hold exactly `text`, replacing whatever it held.

        Creates the file when nothing is there, and makes no directory: nothing at the parent
        raises `FileNotFoundError`, and a directory at `path` raises `IsADirectoryError`.
        """
        raise NotImplementedError

    def append(self, path: Path, text: str) -> None:
        """Add `text` after what the file at `path` holds, creating the file when nothing is there.

        Makes no directory: nothing at the parent raises `FileNotFoundError`, and a directory at
        `path` raises `IsADirectoryError`.
        """
        raise NotImplementedError

    def create_exclusive(self, path: Path, text: str) -> None:
        """Create the file at `path` holding exactly `text`, only when nothing is there.

        A file or a directory at `path` raises `FileExistsError` and leaves it as it was. Makes no
        directory: nothing at the parent raises `FileNotFoundError`.
        """
        raise NotImplementedError

    def list(self, path: Path) -> list[Path]:
        """The files and directories directly inside the directory at `path`, by ascending name.

        Each entry is `path / <name>`; a name starting with `.` is included, and what sits inside a
        directory inside it is not listed. An empty directory gives `[]`. Nothing at `path` raises
        `FileNotFoundError`; a file there raises `NotADirectoryError`.
        """
        raise NotImplementedError

    def exists(self, path: Path) -> bool:
        """`True` when a file or a directory is at `path`, `False` when nothing is.

        Nothing at the parent either is `False` too; nothing is raised.
        """
        raise NotImplementedError

    def make_directories(self, path: Path) -> None:
        """Make a directory at `path`, and each of its ancestors that is not there yet.

        A directory already at `path` is left as it is, what it holds included. A file at `path`
        raises `FileExistsError` and is left as it was.
        """
        raise NotImplementedError

    def remove(self, path: Path) -> None:
        """Take the file at `path` away, leaving every other file and the directory that held it.

        Nothing at `path` raises `FileNotFoundError`.
        """
        raise NotImplementedError

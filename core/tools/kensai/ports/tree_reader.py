"""The tree-reader port — what sits in a directory, what kind a path is, and a file's bytes.

`TreeReader` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it. Nothing here reaches the machine, so a unit that is handed a
reader imports no `open` and calls no `Path` read.

Every path is an absolute `pathlib.Path`. A kind is the one the entry's own `lstat` gives, so a
link at the path is never followed: it is a link whatever it points at. A link earlier in the path
is outside this contract: the real adapter follows it, as the system does, and the fake does not.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

__all__ = ["DiskEntry", "EntryKind", "TreeReader"]


class EntryKind(Enum):
    """What an entry is. `LINK` is a symbolic link, whatever it points at, and `OTHER` is anything
    that is none of the first three, such as a fifo or a socket."""

    FILE = "file"
    DIRECTORY = "directory"
    LINK = "link"
    OTHER = "other"


@dataclass(frozen=True)
class DiskEntry:
    """One entry directly inside a directory: its own name and its kind."""

    name: str
    kind: EntryKind


class TreeReader:
    def entries(self, directory: Path) -> list[DiskEntry]:
        """What sits directly inside `directory`, ascending by name, dot-names included.

        What sits inside a directory inside it is not listed. Nothing at `directory` raises
        `FileNotFoundError`; anything there that is not a directory, a link included, raises
        `NotADirectoryError`.
        """
        raise NotImplementedError

    def kind(self, path: Path) -> EntryKind | None:
        """The kind of what is at `path`, or `None` when nothing is there.

        A missing parent is nothing there too. A link is never followed, and nothing is raised.
        """
        raise NotImplementedError

    def read_bytes(self, path: Path) -> bytes:
        """The whole content of the regular file at `path`, following no link there.

        Nothing at `path` raises `FileNotFoundError` and a directory raises `IsADirectoryError`.
        Anything else that is not a regular file, a link included, raises `OSError`.
        """
        raise NotImplementedError

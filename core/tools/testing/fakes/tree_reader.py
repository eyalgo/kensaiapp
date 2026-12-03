"""The fake of the tree-reader port — a tree of files, links and directories kept in memory.

`FakeTreeReader` never touches the machine's disk: the seed it is built with is its only state, and
it is seeded when it is built, with no way to be seeded later. Every `Path` is read as a pure value,
with `/`, `.parent`, `.parents`, `.name` and equality, and never through a `Path` method that asks
the disk. A seeded link is never resolved, and no method gives its target text, so a path that runs
through a link holds nothing here. `testing.contracts` holds the suite that keeps this fake equal
to the real adapter.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from kensai.ports.tree_reader import DiskEntry, EntryKind, TreeReader

ROOT = Path("/")


class FakeTreeReader(TreeReader):
    def __init__(
        self,
        *,
        files: Mapping[Path, bytes],
        links: Mapping[Path, str],
        directories: Iterable[Path],
        others: Iterable[Path],
    ) -> None:
        """Seed the tree. Every ancestor of a seeded path is a directory, and `directories` adds
        ones that hold nothing. `links` maps a link to its target text.

        A relative path, a path seeded as two kinds, a path inside anything that is not a directory
        and a root that is not a directory are each refused with `ValueError`.
        """
        self._files = dict(files)
        seeded = [
            *((path, EntryKind.FILE) for path in self._files),
            *((path, EntryKind.LINK) for path in links),
            *((path, EntryKind.OTHER) for path in others),
            *((path, EntryKind.DIRECTORY) for path in directories),
        ]
        self._kinds = {ROOT: EntryKind.DIRECTORY}
        for path, kind in seeded:
            if not path.is_absolute():
                raise ValueError(f"a seeded path is absolute, and {path} is not")
            if self._kinds.setdefault(path, kind) is not kind:
                raise ValueError(f"a seed cannot hold {path} as two kinds")
        for path, _ in seeded:
            for ancestor in path.parents:
                if self._kinds.setdefault(ancestor, EntryKind.DIRECTORY) is not EntryKind.DIRECTORY:
                    raise ValueError(f"a seed cannot hold {ancestor} and {path} inside it")

    def entries(self, directory: Path) -> list[DiskEntry]:
        kind = self.kind(directory)
        if kind is None:
            raise _failure(errno.ENOENT, directory)
        if kind is not EntryKind.DIRECTORY:
            raise _failure(errno.ENOTDIR, directory)
        return sorted(
            (
                DiskEntry(path.name, inside)
                for path, inside in self._kinds.items()
                if path.parent == directory and path != directory
            ),
            key=lambda entry: entry.name,
        )

    def kind(self, path: Path) -> EntryKind | None:
        return self._kinds.get(path)

    def read_bytes(self, path: Path) -> bytes:
        kind = self.kind(path)
        if kind is None:
            raise _failure(errno.ENOENT, path)
        if kind is EntryKind.DIRECTORY:
            raise _failure(errno.EISDIR, path)
        if kind is not EntryKind.FILE:
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        return self._files[path]


def _failure(code: int, path: Path) -> OSError:
    """The disk's error for `code` at `path`: `OSError` picks the subclass from it."""
    return OSError(code, os.strerror(code), str(path))

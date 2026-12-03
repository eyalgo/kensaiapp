"""The fake of the filesystem port — files and directories kept in memory.

`FakeFileSystem` never touches the machine's disk: what it was built with and what is done to it
afterwards are its only state. Every `Path` is read as a pure value, with `/`, `.parent`,
`.parents`, `.name` and equality, and never through a `Path` method that asks the disk. It is
seeded when it is built and has no way to be seeded later. `testing.contracts` holds the suite
that keeps it equal to the real adapter.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Mapping
from pathlib import Path

from kensai.ports.filesystem import FileSystem

ROOT = Path("/")


class FakeFileSystem(FileSystem):
    def __init__(self, files: Mapping[Path, str]) -> None:
        if ROOT in files:
            raise ValueError("a seed cannot hold '/': the root is always a directory")
        for path in files:
            for ancestor in path.parents:
                if ancestor in files:
                    raise ValueError(f"a seed cannot hold {ancestor} and {path} inside it")
        self._files = dict(files)
        self._directories = {ROOT}
        for path in self._files:
            self._directories.update(path.parents)

    def read(self, path: Path) -> str:
        if path in self._directories:
            raise _error(IsADirectoryError, errno.EISDIR, path)
        if path not in self._files:
            raise _error(FileNotFoundError, errno.ENOENT, path)
        return self._files[path]

    def write(self, path: Path, text: str) -> None:
        self._refuse_a_directory_or_a_missing_parent(path)
        self._files[path] = text

    def append(self, path: Path, text: str) -> None:
        self._refuse_a_directory_or_a_missing_parent(path)
        self._files[path] = self._files.get(path, "") + text

    def create_exclusive(self, path: Path, text: str) -> None:
        if path in self._files or path in self._directories:
            raise _error(FileExistsError, errno.EEXIST, path)
        if path.parent not in self._directories:
            raise _error(FileNotFoundError, errno.ENOENT, path)
        self._files[path] = text

    def list(self, path: Path) -> list[Path]:
        if path in self._files:
            raise _error(NotADirectoryError, errno.ENOTDIR, path)
        if path not in self._directories:
            raise _error(FileNotFoundError, errno.ENOENT, path)
        inside = [entry for entry in (*self._files, *self._directories) if entry.parent == path]
        return sorted((entry for entry in inside if entry != path), key=lambda entry: entry.name)

    def exists(self, path: Path) -> bool:
        return path in self._files or path in self._directories

    def make_directories(self, path: Path) -> None:
        if path in self._files:
            raise _error(FileExistsError, errno.EEXIST, path)
        self._directories.add(path)
        self._directories.update(path.parents)

    def remove(self, path: Path) -> None:
        if path in self._directories:
            raise _error(IsADirectoryError, errno.EISDIR, path)
        if path not in self._files:
            raise _error(FileNotFoundError, errno.ENOENT, path)
        del self._files[path]

    def _refuse_a_directory_or_a_missing_parent(self, path: Path) -> None:
        # A directory at the path is checked before a missing parent, the order the disk's own
        # errors imply: a directory is never "nothing at the parent".
        if path in self._directories:
            raise _error(IsADirectoryError, errno.EISDIR, path)
        if path.parent not in self._directories:
            raise _error(FileNotFoundError, errno.ENOENT, path)


def _error(kind: type[OSError], code: int, path: Path) -> OSError:
    # The disk's three arguments, so a caller reads the same `.errno` and `.filename`.
    return kind(code, os.strerror(code), str(path))

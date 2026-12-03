"""The real tree reader — the machine's directory entries, their kinds and their bytes.

This is the one module under `kensai/` that reads directory entries and kinds for the `TreeReader`
port; everything else is handed a reader.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path

from kensai.ports.tree_reader import DiskEntry, EntryKind, TreeReader

__all__ = ["DiskTreeReader"]

# `O_NOFOLLOW` refuses a link at the path, and `O_NONBLOCK` lets a fifo with no writer open at once
# instead of waiting for one, so the file's kind is read from what was opened, with nothing able to
# swap the path in between.
_OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class DiskTreeReader(TreeReader):
    def entries(self, directory: Path) -> list[DiskEntry]:
        # `scandir` follows a link, so the path's own kind is asked first.
        try:
            mode = os.lstat(directory).st_mode
        except NotADirectoryError as error:
            # The system says "not a directory" of a path under a file; the port calls that
            # nothing there.
            raise _failure(errno.ENOENT, directory) from error
        if not stat.S_ISDIR(mode):
            raise _failure(errno.ENOTDIR, directory)
        with os.scandir(directory) as found:
            return sorted(
                (DiskEntry(entry.name, _kind_of_entry(entry)) for entry in found),
                key=lambda entry: entry.name,
            )

    def kind(self, path: Path) -> EntryKind | None:
        # The port raises nothing, so a path the system refuses to look up (a name too long, a NUL
        # in it, a parent it may not search) answers as nothing there.
        try:
            mode = os.lstat(path).st_mode
        except (OSError, ValueError):
            return None
        if stat.S_ISLNK(mode):
            return EntryKind.LINK
        if stat.S_ISDIR(mode):
            return EntryKind.DIRECTORY
        if stat.S_ISREG(mode):
            return EntryKind.FILE
        return EntryKind.OTHER

    def read_bytes(self, path: Path) -> bytes:
        try:
            descriptor = os.open(path, _OPEN_FLAGS)
        except NotADirectoryError as error:
            raise _failure(errno.ENOENT, path) from error
        try:
            mode = os.fstat(descriptor).st_mode
            if stat.S_ISDIR(mode):
                raise _failure(errno.EISDIR, path)
            if not stat.S_ISREG(mode):
                raise OSError(errno.EINVAL, "not a regular file", str(path))
            with open(descriptor, "rb", closefd=False) as handle:
                return handle.read()
        finally:
            os.close(descriptor)


def _kind_of_entry(entry: os.DirEntry[str]) -> EntryKind:
    # What the directory listing already knows, so no entry is looked up a second time.
    if entry.is_symlink():
        return EntryKind.LINK
    if entry.is_dir(follow_symlinks=False):
        return EntryKind.DIRECTORY
    if entry.is_file(follow_symlinks=False):
        return EntryKind.FILE
    return EntryKind.OTHER


def _failure(code: int, path: Path) -> OSError:
    """The error the system raises for `code` at `path`: `OSError` picks the subclass from it."""
    return OSError(code, os.strerror(code), str(path))

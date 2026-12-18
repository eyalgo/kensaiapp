"""The referent tree port — what the directional check and the copy declaration read off the disk.

The directional check reads the journey's files and folders. The copy declaration and the `commit`
and `advance` operations ask only for `resolved`, to turn a `--copied-from` folder, or the `--repo`
folder, into an absolute path.

`ReferentTree` is a plain class: the real adapter subclasses it. A path may be relative, and is then
read from the working directory.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["ReferentTree"]


class ReferentTree:
    def is_file(self, path: Path) -> bool:
        """A file is at `path`, a link to one followed.

        `False` for nothing at the path and for a path the system will not look up. Never raises.
        """
        raise NotImplementedError

    def is_directory(self, path: Path) -> bool:
        """A directory is at `path`, a link to one followed.

        `False` for nothing at the path and for a path the system will not look up. Never raises.
        """
        raise NotImplementedError

    def names(self, directory: Path) -> list[str]:
        """The names directly inside `directory`, dot-names included, in no stated order.

        A link or a folder inside is a name like any other. A directory that cannot be listed
        raises the `OSError` the system gives, `PermissionError` included.
        """
        raise NotImplementedError

    def read_text(self, path: Path) -> str:
        """The file's whole text as UTF-8, a link followed, `\\r\\n` and `\\r` read as `\\n`.

        Raises `OSError` for a file that is absent or cannot be opened, and `UnicodeDecodeError`
        for bytes that are not UTF-8.
        """
        raise NotImplementedError

    def resolved(self, path: Path) -> Path:
        """`path` as an absolute path with every link and every `..` resolved.

        Nothing needs to be at the path.
        """
        raise NotImplementedError

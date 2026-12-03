"""The copy port — make a fresh folder for one fetch, and write a served file into it.

`CopyWriter.new_root` makes an empty folder that no other call returns. `CopyWriter.write` writes
one file below a root, making its parent folders, and refuses a file that is already there.
`CopyWriter` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it.

Nothing here reaches the machine, so a unit that is handed a writer makes no folder and opens no
file.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

__all__ = ["CopyWriter"]


class CopyWriter:
    def new_root(self) -> Path:
        raise NotImplementedError

    def write(self, root: Path, relative: PurePosixPath, data: bytes) -> None:
        raise NotImplementedError

"""The real copy writer — one fresh folder under a handed parent for each fetch.

`TemporaryCopyWriter.new_root` makes a folder named `kensaiapp-served-skills-*` under the parent it
was handed, makes a `copy` folder inside it, and returns the `copy` folder. The agent runner hands
it the system's temporary directory, which is outside every checkout, so `git status` never shows a
copy, and two fetches never share a folder. `write` creates each file exclusively and writes its
bytes as given. A copy is not removed after its run, because the run is detached and may outlast
the runner, and a later reading of the run points at the copy.
"""

from __future__ import annotations

import tempfile
from pathlib import Path, PurePosixPath

from kensai.ports.served_copy import CopyWriter

__all__ = ["TemporaryCopyWriter"]

_RUN_FOLDER_PREFIX = "kensaiapp-served-skills-"
# A folder of its own below the run folder, so the copy holds the fetched files and nothing the
# runner builds beside it.
_COPY_FOLDER = "copy"


class TemporaryCopyWriter(CopyWriter):
    def __init__(self, parent: Path) -> None:
        self._parent = parent

    def new_root(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix=_RUN_FOLDER_PREFIX, dir=self._parent)) / _COPY_FOLDER
        root.mkdir()
        return root

    def write(self, root: Path, relative: PurePosixPath, data: bytes) -> None:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as file:
            file.write(data)

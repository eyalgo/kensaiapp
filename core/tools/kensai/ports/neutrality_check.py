"""The neutrality check port — what the marker code asks of the vendor-neutrality check.

`NeutralityCheck` is a plain class: the real adapter subclasses it.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["NeutralityCheck"]


class NeutralityCheck:
    def scans(self, path: str) -> bool:
        """`path`, normalised and from the work tree's top, is under a folder the check scans."""
        raise NotImplementedError

    def project_names(self, root: Path) -> set[str]:
        """The names of the project folders under `root`'s `system/projects/`.

        Empty when that folder is not there.
        """
        raise NotImplementedError

    def reports(self, path: str, text: str, project_names: set[str]) -> bool:
        """The check would report `text` written into `path`, given those project names."""
        raise NotImplementedError

    def without_names(self, text: str) -> str:
        """`text` with every path into `system/projects/` taken out, then every dated journey name.

        Whitespace is left as it falls. This is wider than what `reports` finds.
        """
        raise NotImplementedError

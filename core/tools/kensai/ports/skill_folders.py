"""The skill-folders port — which folder a skill's name names under a root.

`SkillFolders` is a plain class: the real adapter subclasses it.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["SkillFolders"]


class SkillFolders:
    def folder(self, root: Path, name: str) -> Path | None:
        """The one folder `name` names under `root`, relative to `root`.

        The answer is None when `name` names no folder, names more than one, or is no skill name
        at all. A flat link into a group answers as the group's folder. The relative answer is the
        path to read under `root` and the path to ask git about.
        """
        raise NotImplementedError

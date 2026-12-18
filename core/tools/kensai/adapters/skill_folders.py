"""The skill-path-backed `SkillFolders` — the one module under `kensai/` asking `skill_path`."""

from __future__ import annotations

import os
from pathlib import Path

import skill_path
from kensai.ports.skill_folders import SkillFolders

__all__ = ["SkillPathFolders"]


class SkillPathFolders(SkillFolders):
    """The skill lookup's single found folder, as a path relative to the root."""

    def folder(self, root: Path, name: str) -> Path | None:
        resolution = skill_path.resolve_skill_dir(root, name)
        if resolution.status != skill_path.FOUND or resolution.path is None:
            return None
        return Path(os.path.relpath(resolution.path, root))

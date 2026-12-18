"""version_source.py — what the three version resolvers ask of a source file.

A skill, a prompt and a workflow each name a version in their file and a commit that last touched
it. This module answers both from the ports it is handed, and imports no process, file or tool
module: the package holds decisions only.

Every way git can fail to answer is the same answer here, none, because a trailer without a value
is a commit that goes ahead without it. A failed run is a `GitError`. The shared git adapter starts
git inside the folder, so a host folder that is gone raises `FileNotFoundError` and never reaches
git. The git port refuses a revision that starts with `-`, which a damaged pin can record, with a
`ValueError`.

The frontmatter pattern is the one in `version_patterns.py`, which the marker code reads too. This
reader splits lines its own way.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kensai.domain.commit_builder.version_patterns import FRONTMATTER_VERSION
from kensai.ports.filesystem import FileSystem
from kensai.ports.git import Git, GitError
from kensai.ports.pinned_source import PinnedSources
from kensai.ports.skill_folders import SkillFolders

__all__ = ["SourceFiles", "frontmatter_version", "last_commit", "pinned_last_commit"]


@dataclass(frozen=True)
class SourceFiles:
    """What the resolvers reach the machine through: the disk, the pins and the skill folders."""

    disk: FileSystem
    pins: PinnedSources
    skills: SkillFolders


def frontmatter_version(path: Path, *, disk: FileSystem) -> str | None:
    """The version the file's frontmatter declares, or None.

    None for a file that is absent or cannot be read, for one with no closed frontmatter block,
    and for one whose block has no version line. A file that is not UTF-8 still raises.
    """
    try:
        lines = disk.read(path).splitlines()
    except OSError:
        return None
    if not lines or lines[0].strip() != "---":
        return None
    try:
        frontmatter_end = lines.index("---", 1)
    except ValueError:
        return None
    for line in lines[1:frontmatter_end]:
        match = FRONTMATTER_VERSION.match(line)
        if match:
            return match.group(1)
    return None


def last_commit(repo: Path, path: str, *, revision: str, git: Git) -> str | None:
    """The id of the last commit that touched `path` in `revision`, or None.

    None when no commit touched the path, git could not answer, or the port refused `revision`.
    """
    try:
        return git.last_commit_touching(repo, path, revision=revision)
    except (GitError, OSError, ValueError):
        return None


def pinned_last_commit(root: Path, path: str, *, git: Git, files: SourceFiles) -> str | None:
    """The last commit that touched `path` under `root`, at `HEAD` of `root`.

    Where `root` is a pin, git is asked in the host the pin records and at the commit it records,
    so a later host commit changes nothing. A pin that records no commit gives None and git is
    never asked.
    """
    pinned = files.pins.of_core(root / "core")
    if pinned is None:
        return last_commit(root, path, revision="HEAD", git=git)
    if pinned.head is None:
        return None
    return last_commit(pinned.host_root, path, revision=pinned.head, git=git)

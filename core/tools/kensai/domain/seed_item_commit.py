"""Gathers the seeds a commit records, with their counterparts, through `Git`.

Pure: it reaches git only through the `Git` it is handed. A seed path is only ever a key to look
up, never an argument to git, so no file name can be read as an option.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from kensai.domain.seed_item_judgment import RefusedItem, StampedItems, judge_seed
from kensai.domain.seed_positions import SEEDBED_FOLDERS, seed_name
from kensai.ports.git import Git, GitError, TreeEntry

__version__ = "1.0.0"

__all__ = ["UnreadableSeed", "check_staged"]

# The mode of a gitlink, whose entry names a commit of another repository and no blob.
_GITLINK_MODE = "160000"


class UnreadableSeed(Exception):
    """A seed the commit records whose content is not UTF-8 text."""

    def __init__(self, path: str) -> None:
        super().__init__(f"{path} is not UTF-8 text")
        self.path = path


def check_staged(
    repo: Path, *, git: Git, merged: Sequence[str], stamped: StampedItems
) -> list[tuple[str, RefusedItem]]:
    """Return every refused item of every seed the index of `repo` adds or changes, with its path.

    `merged` holds the full ids of the commits being merged, each a base beside `HEAD`. A
    `GitError` reaches the caller, except from `head`, where it means the branch has no commit.
    """
    staged = _seeds(git.staged_entries(repo, under=SEEDBED_FOLDERS))
    try:
        head = git.head(repo)
    except GitError:
        head = None
    last = {} if head is None else _seeds_of(repo, head, git=git)
    bases = [last, *(_seeds_of(repo, commit, git=git) for commit in merged)]
    refused = []
    for path, entry in staged.items():
        if last.get(path) == entry:
            continue
        text = _seed_text(repo, path, entry, git=git)
        counterparts = [
            git.blob_text(repo, other.object_id)
            for base in bases
            for other in _counterparts(path, base, staged)
        ]
        refused += [(path, item) for item in judge_seed(text, counterparts, stamped)]
    return refused


def _seeds(entries: Mapping[str, TreeEntry]) -> dict[str, TreeEntry]:
    """The entries at a seed position that name a file."""
    return {
        path: entry
        for path, entry in entries.items()
        if seed_name(path) is not None and entry.mode != _GITLINK_MODE
    }


def _seeds_of(repo: Path, commit: str, *, git: Git) -> dict[str, TreeEntry]:
    return _seeds(git.tree_entries(repo, commit, under=SEEDBED_FOLDERS))


def _counterparts(
    path: str, base: Mapping[str, TreeEntry], staged: Mapping[str, TreeEntry]
) -> list[TreeEntry]:
    """What `base` holds of the seed at `path`: the same path, or where it was moved from.

    A seed of the same name counts only where the commit keeps no seed at its path, so a copy
    beside its kept original is a new seed.
    """
    if path in base:
        return [base[path]]
    name = seed_name(path)
    return [
        entry
        for other, entry in base.items()
        if other not in staged and seed_name(other) == name
    ]


def _seed_text(repo: Path, path: str, entry: TreeEntry, *, git: Git) -> str:
    try:
        return git.blob_bytes(repo, entry.object_id).decode("utf-8")
    except UnicodeDecodeError:
        raise UnreadableSeed(path) from None

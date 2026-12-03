"""The git port — what a tool asks of git, so no call site builds raw git argv.

`Git` is a plain class, never a structural interface: the real adapter subclasses it, and a fake
satisfies it by subclassing it. A failed git run raises `GitError`.

The operations read `HEAD`, a revision and the log, make a commit and a worktree, and read what
the index, a commit's tree and a blob hold. `top_level` finds the work tree a folder sits in,
`tree_listing` lists every blob and submodule entry of a commit, and `blob_bytes` reads a blob
undecoded. `TreeEntry` is what the index or a tree holds for one path.

Nothing here reaches the machine, so a unit that is handed a `Git` imports no `subprocess`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Git", "GitError", "TreeEntry"]


@dataclass(frozen=True)
class TreeEntry:
    """One path as git records it: two entries are equal when mode and content both are."""

    mode: str
    """git's six-digit octal mode, such as `100644` or `100755`."""
    object_id: str
    """The full object id of the path's blob, or of the commit a submodule entry pins."""


class GitError(Exception):
    """A git run that ended with a non-zero exit code; carries the code and the standard error."""

    def __init__(self, exit_code: int, stderr: str) -> None:
        super().__init__(f"git exited with code {exit_code}: {stderr}")
        self.exit_code = exit_code
        self.stderr = stderr


class Git:
    """Every operation runs in `repo`, the absolute path of a repository or one of its worktrees."""

    def head(self, repo: Path) -> str:
        """Return the full object id of the commit `HEAD` names."""
        raise NotImplementedError

    def rev_parse(self, repo: Path, revision: str) -> str:
        """Return the full object id `revision` names."""
        raise NotImplementedError

    def log(self, repo: Path, revisions: str, *, format: str) -> list[str]:
        """Return the commits git's log lists for `revisions`, in git's order.

        Each commit is rendered by git from `format`, a string of git's pretty-format placeholders
        (`%H`, `%s`, `%B` and the rest).
        """
        raise NotImplementedError

    def commit(self, repo: Path, message: str) -> None:
        """Record what is staged in `repo` as a new commit whose message is `message`."""
        raise NotImplementedError

    def worktree_add(self, repo: Path, path: Path, *, branch: str, start: str) -> None:
        """Create the branch `branch` at the commit `start` names and check it out at `path`.

        `path` is the absolute path of a new worktree.
        """
        raise NotImplementedError

    def staged_entries(self, repo: Path, *, under: Sequence[str]) -> dict[str, TreeEntry]:
        """Return every stage-0 path of the index inside a folder `under` names.

        Each folder is relative to the top level and has no trailing `/`; a folder of `.` names
        the top level, so the answer is then every path of the repository. Each key is a path
        relative to the top level. The index is the one git's own environment names, so a
        hook's temporary index is the one read when git set it. An empty `under` names no
        folder, so the answer is empty.
        """
        raise NotImplementedError

    def tree_entries(
        self, repo: Path, revision: str, *, under: Sequence[str]
    ) -> dict[str, TreeEntry]:
        """Return the blobs the commit `revision` names holds inside the folders of `under`.

        Folders, a folder of `.` included, keys and an empty `under` are as `staged_entries`
        has them.
        """
        raise NotImplementedError

    def blob_text(self, repo: Path, object_id: str) -> str:
        """Return the content of the blob `object_id` names, decoded as UTF-8.

        A byte that is not UTF-8 reads as the replacement character U+FFFD, so two blobs that
        differ can read as equal text; compare `TreeEntry` values to ask whether they differ.
        """
        raise NotImplementedError

    def top_level(self, repo: Path) -> Path:
        """Return the absolute top-level directory of the work tree `repo` sits in.

        `repo` may be any folder inside it. `GitError` when `repo` is in no work tree.
        """
        raise NotImplementedError

    def tree_listing(self, repo: Path, revision: str) -> dict[str, TreeEntry]:
        """Return every blob and submodule entry the commit `revision` names holds, at any depth.

        Each key is a path from the top level, whatever folder `repo` names. A regular file's mode
        is `100644` or `100755`, a symbolic link's `120000`, and a submodule's `160000`, whose
        `object_id` is the commit it pins. Trees are not entries. A path byte that is not UTF-8 is
        kept in the key as Python's `surrogateescape` error handler keeps it.
        """
        raise NotImplementedError

    def blob_bytes(self, repo: Path, object_id: str) -> bytes:
        """Return the content of the blob `object_id` names, exactly as stored."""
        raise NotImplementedError

"""The git port — what a tool asks of git, so no call site builds raw git argv.

`Git` is a plain class, never a structural interface: the real adapter subclasses it, and a fake
satisfies it by subclassing it. A failed git run raises `GitError`, except where an operation
returns the finished run: staging and `commit_index` hand git's own refusal back with its output,
for the caller to relay.

The operations read `HEAD`, a revision, a merge base, the log and the last commit that touched a
path, make a commit and a worktree, and read what the index, a commit's tree and a blob hold.
`current_branch`, `changed_files`, `config_values`, `add_config_value` and `blob_id` answer what
the branch marker guard and the copy declarations ask of a branch. `committed_changes` and
`committed_diff` read what a branch committed since it left a base, from committed objects only, as
the changelog check asks. `top_level` finds the work tree
a folder sits in, `tree_listing` lists every blob and submodule entry of a commit, and `blob_bytes`
reads a blob undecoded. `git_path` names a file of the git directory. `TreeEntry` is what the index
or a tree holds for one path. `changes_against` gives the files each of many commits changed, and
`FileChange` is one of them.

The index operations list an index's entries and set them, fill an index from a commit, list the
staged paths and the paths a set of values matches, stage removals and additions, commit from an
index, and make or discard a private one. `IndexEntry` is one path at one stage of an index. An
`index_file` names the index an operation works on; None means the one git's environment names.

`MergingGit`, the base class in `git_merging.py`, adds `merge`, `commit_staged`, `is_ancestor`,
`short_id` and `one_line_log`, the calls the commit builder asks of git. It is not in `__all__`.

Nothing here reaches the machine, so a unit that is handed a `Git` imports no `subprocess`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from kensai.ports.git_merging import MergingGit
from kensai.ports.process_runner import Completed

__all__ = ["FileChange", "Git", "GitError", "IndexEntry", "TreeEntry"]


@dataclass(frozen=True)
class TreeEntry:
    """One path as git records it: two entries are equal when mode and content both are."""

    mode: str
    """git's six-digit octal mode, such as `100644` or `100755`."""
    object_id: str
    """The full object id of the path's blob, or of the commit a submodule entry pins."""


@dataclass(frozen=True)
class IndexEntry:
    """One path at one stage of an index."""

    path: str
    """From the top level; a byte that is not UTF-8 is kept as `surrogateescape` keeps it."""
    mode: str
    """git's six-digit octal mode."""
    object_id: str
    stage: int
    """0, or 1 to 3 for the sides of a conflict."""


@dataclass(frozen=True)
class FileChange:
    """One file a commit changed."""

    path: str
    """From the top level; a renamed file's is the new one."""
    is_new: bool
    """The other commit holds no such file. A file git reads as renamed is not new."""
    added: int
    """Lines, as `removed` is. Both are 0 for a binary file."""
    removed: int


class GitError(Exception):
    """A git run that ended with a non-zero exit code; carries the code and the standard error."""

    def __init__(self, exit_code: int, stderr: str) -> None:
        super().__init__(f"git exited with code {exit_code}: {stderr}")
        self.exit_code = exit_code
        self.stderr = stderr


class Git(MergingGit):
    """Every operation runs in `repo`, the absolute path of a repository or one of its worktrees."""

    def head(self, repo: Path) -> str:
        """Return the full object id of the commit `HEAD` names."""
        raise NotImplementedError

    def rev_parse(self, repo: Path, revision: str) -> str:
        """Return the full object id `revision` names."""
        raise NotImplementedError

    def merge_base(self, repo: Path, *revisions: str) -> str | None:
        """Return the full object id of the merge base of `revisions`, or None when there is none.

        With more than two, it is the base of the first and a merge of the rest. A revision git
        cannot resolve raises `GitError`.
        """
        raise NotImplementedError

    def log(self, repo: Path, revisions: str, *, format: str) -> list[str]:
        """Return the commits git's log lists for `revisions`, in git's order.

        Each commit is rendered by git from `format`, a string of git's pretty-format placeholders
        (`%H`, `%s`, `%B` and the rest).
        """
        raise NotImplementedError

    def last_commit_touching(self, repo: Path, path: str, *, revision: str) -> str | None:
        """Return the full object id of the last commit that touched `path` in `revision`'s history.

        `path` is relative to `repo` and is text, not a `Path`: a `/` at its end is kept, and
        makes it name a folder only. The answer is None when no commit there touched it. A
        `revision` that starts with `-` raises `ValueError` before git starts.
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

    def git_path(self, repo: Path, name: str) -> Path:
        """Return the absolute path git gives `name` inside the git directory of `repo`'s work tree.

        The path is given whether or not a file is there. A linked worktree's own git directory
        is the one named. `GitError` when `repo` is in no repository.
        """
        raise NotImplementedError

    def index_entries(self, repo: Path, *, index_file: Path | None) -> list[IndexEntry]:
        """Return every entry of the index, at every stage, in index order.

        The whole index is listed, whatever folder `repo` names.
        """
        raise NotImplementedError

    def set_index_entries(
        self,
        repo: Path,
        entries: Sequence[IndexEntry],
        *,
        removed: Sequence[str],
        index_file: Path | None,
    ) -> None:
        """Remove every stage of each path in `removed`, then write each of `entries`.

        Paths are from the top level, and reach git as data, never as arguments.
        """
        raise NotImplementedError

    def fill_index(self, repo: Path, revision: str | None, *, index_file: Path) -> None:
        """Make the index at `index_file` hold exactly `revision`'s tree, or nothing for None."""
        raise NotImplementedError

    def staged_paths(self, repo: Path) -> list[str]:
        """Return the paths whose index entry differs from `HEAD`, from the top level.

        Rename detection is off, so a staged rename is its two halves: the deletion of the old
        path and the addition of the new. Only the index is read, never the working tree. Each
        path is in its raw bytes, never C-quoted as git renders a name for display: a quoted
        `見本.md` would match no path a caller declared.
        """
        raise NotImplementedError

    def changed_paths(self, repo: Path, revision: str) -> list[str]:
        """Return the paths that differ between `revision` and the working tree, from the top level.

        They come in git's order. A staged edit counts and so does an unstaged one, and an
        untracked file does not. Rename detection is off, so a rename is its two halves. Each
        path is in its raw bytes, as `staged_paths` gives it. A `revision` that starts with `-`
        raises `ValueError` before git starts, and a failed run raises `GitError`.
        """
        raise NotImplementedError

    def changes_against(
        self, repo: Path, parents: Mapping[str, str]
    ) -> dict[str, list[FileChange]]:
        """Return the files each commit of `parents` changed against the commit it maps to.

        Both are full object ids. One git run answers for all of them, and an empty `parents`
        starts none. A commit git does not hold is left out of the answer, and a commit to compare
        with that git does not hold raises `GitError`. Rename detection is on.
        """
        raise NotImplementedError

    def current_branch(self, repo: Path) -> str | None:
        """Return the short name of the branch `HEAD` names, or None on a detached `HEAD`.

        `GitError` when `repo` is in no repository.
        """
        raise NotImplementedError

    def changed_files(
        self, repo: Path, revision: str
    ) -> list[tuple[str, str, str | None]] | None:
        """Return the working tree's changes against `revision`, renames paired.

        Each is `(status, old_path, new_path)`, the new path set only for a rename or a copy, and
        a `\\r\\n` or `\\r` in a path reads as `\\n`. None when git's listing ends inside a record.
        A failed comparison raises `GitError`, a byte that is not UTF-8 raises
        `UnicodeDecodeError`, and a `revision` that starts with `-` raises `ValueError` before git
        starts.
        """
        raise NotImplementedError

    def committed_changes(
        self, repo: Path, base: str, revision: str
    ) -> list[tuple[str, str, str | None]] | None:
        """Return what `revision` changed since it left `base`, renames paired.

        Only committed objects are read, never the index or the working tree. Each change is
        `(status, old_path, new_path)`, the new path set only for a rename or a copy. A path byte
        that is not UTF-8 is kept as `surrogateescape` keeps it, and a `\\r` stays. None when git's
        listing ends inside a record. A git error, such as a `revision` that does not resolve, no
        merge base, or a `repo` git cannot use, raises `GitError`; a `base` that starts with `-`
        raises `ValueError` before git starts. A `revision` that starts with `-` is not refused, and
        the runner's `OSError` is let through, meaning the git program did not start.
        """
        raise NotImplementedError

    def committed_diff(
        self, repo: Path, base: str, revision: str, *, paths: Sequence[str]
    ) -> str:
        """Return the text of the diff of `paths` over the span `committed_changes` reads.

        No context lines are asked for. Each path is taken literally, no colour or external diff
        setting reaches the text, and a byte that is not UTF-8 reads as U+FFFD. Failures are those
        of `committed_changes`.
        """
        raise NotImplementedError

    def config_values(self, repo: Path, key: str) -> list[str]:
        """Return every value stored under `key`, in order, one for each line git prints.

        An empty list when the key is unset; any other failure raises `GitError`.
        """
        raise NotImplementedError

    def add_config_value(self, repo: Path, key: str, value: str) -> None:
        """Add one value under `key`; `GitError`, holding git's own reason, when git refuses."""
        raise NotImplementedError

    def blob_id(self, repo: Path, content: bytes) -> str:
        """Return the id `content` has as a blob of `repo`, the bytes taken exactly as they are.

        `GitError` when `repo` is in no repository.
        """
        raise NotImplementedError

    def repo_prefix(self, repo: Path) -> str:
        """Return where `repo` sits in its work tree: `""` at the top, else ending in `/`."""
        raise NotImplementedError

    def matching_paths(self, repo: Path, values: Sequence[str]) -> set[str]:
        """Return the index's paths that `values` match, read as `git add` reads them in `repo`.

        Paths are from the top level. A value that matches nothing adds nothing, and an empty
        `values` names nothing, so the answer is empty.
        """
        raise NotImplementedError

    def stage_removals(self, repo: Path, paths: Sequence[str]) -> Completed:
        """`git rm` the paths, each relative to `repo` and never read as an option.

        git's refusal is returned, not raised. An empty `paths` starts nothing and succeeds.
        """
        raise NotImplementedError

    def stage_additions(self, repo: Path, paths: Sequence[str]) -> Completed:
        """`git add` the paths, on the terms of `stage_removals`."""
        raise NotImplementedError

    def commit_index(
        self,
        repo: Path,
        message: str,
        *,
        index_file: Path | None,
        allow_empty: bool,
        only: Sequence[str],
    ) -> Completed:
        """Record a commit, running the repository's commit hooks, and return the finished run.

        It is made from `index_file` when one is given, and as git's `--only` of `only` when
        that is non-empty. `message` is cleaned up as `git commit -m` cleans one up. git's
        refusal is returned, not raised.
        """
        raise NotImplementedError

    def private_index(self, repo: Path) -> Path:
        """Return an absolute path for a new index inside the git directory of `repo`.

        No other call is given the same path, and no file is there yet.
        """
        raise NotImplementedError

    def discard_index(self, index_file: Path) -> None:
        """Remove what `private_index` made and anything git wrote there, as far as it can.

        It never raises for a file it cannot remove: the commit it served has already ended.
        """
        raise NotImplementedError

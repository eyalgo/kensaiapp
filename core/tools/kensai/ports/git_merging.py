"""The five calls the commit builder asks of git beyond the rest of the git port.

`MergingGit` is the base class `Git` subclasses, so the port reads as one class with the operations
of both files. Like `Git`, it is a plain class: the real adapter subclasses it through `Git`, and a
fake satisfies it the same way. `merge` and `commit_staged` hand git's own refusal back with its
output, for the caller to relay; `is_ancestor`, `short_id` and `one_line_log` raise the port's
`GitError` on a failed run, which `is_ancestor` reads as no only for git's answer of no.

Nothing here reaches the machine, so a unit that is handed a `Git` imports no `subprocess`.
"""

from __future__ import annotations

from pathlib import Path

from kensai.ports.process_runner import Completed


class MergingGit:
    def merge(
        self, repo: Path, revision: str, *, message: str | None, verbatim: bool
    ) -> Completed:
        """`git merge --no-ff` of `revision`, running the repository's hooks; return the run.

        With a `message` it commits in one step with that message. With `None` it stops before the
        commit, as `--no-commit` does. `verbatim` keeps the message through git's cleanup.
        `revision` reaches git unrefused. git's refusal is returned, not raised.
        """
        raise NotImplementedError

    def commit_staged(self, repo: Path, message: str, *, verbatim: bool) -> Completed:
        """Record what is staged as `git commit -m` does, running the hooks; return the run.

        `verbatim` keeps the message through git's cleanup. git's refusal is returned, not raised.
        """
        raise NotImplementedError

    def is_ancestor(self, repo: Path, ancestor: str, descendant: str) -> bool:
        """True when `ancestor` is `descendant` or an ancestor of it, and False when git says no.

        Raises `GitError` when git fails to answer at all.
        """
        raise NotImplementedError

    def short_id(self, repo: Path, revision: str) -> str:
        """The abbreviated object id of `revision`. Raises `GitError` on a failed run."""
        raise NotImplementedError

    def one_line_log(self, repo: Path, revision: str) -> str:
        """The commit's `%h %s` line. Raises `GitError` on a failed run."""
        raise NotImplementedError

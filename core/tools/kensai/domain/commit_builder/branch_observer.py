"""branch_observer.py — what a branch carries since it left a base, from committed objects.

The observer is handed the shared `Git` port and asks it: the changes, the diff of the changed
changelogs and the bytes of one file at the branch. It never reads the working tree or the index.
"""

from __future__ import annotations

import re
from pathlib import Path

from kensai.domain.commit_builder.marker_at_ref import blob_at_ref
from kensai.ports.git import Git, GitError

__all__ = ["GitBranchObserver", "_added_line_numbers"]

_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitBranchObserver:
    """What the changelog check learns from the repository, through the `Git` port it is built
    with and committed objects only. A plain class, the port the check is given: a test passes a
    subclass that forwards to it. Each answer is ``None`` when Git could not give one.

    `GitError` and `ValueError` read as no answer. An `OSError` is never caught: a host with no
    git must end in that error, and `None` there would let `--check-only` pass."""

    def __init__(self, git: Git) -> None:
        self._git_port = git

    def changes(
        self, repo: str, base: str, branch: str
    ) -> list[tuple[str, str, str | None]] | None:
        try:
            return self._git_port.committed_changes(Path(repo), base, branch)
        except (GitError, ValueError):
            return None

    def added_line_numbers(
        self, repo: str, base: str, branch: str, old_path: str, new_path: str | None
    ) -> list[int] | None:
        paths = [old_path] if new_path is None else [old_path, new_path]
        try:
            diff = self._git_port.committed_diff(Path(repo), base, branch, paths=paths)
        except (GitError, ValueError):
            return None
        return _added_line_numbers(diff)

    def branch_file_lines(self, repo: str, branch: str, path: str) -> list[str] | None:
        blob = blob_at_ref(repo, path, branch, git=self._git_port)
        if blob is None:
            return None
        return blob.decode("utf-8", errors="replace").split("\n")


def _added_line_numbers(diff: str) -> list[int]:
    """The branch-side numbers of the lines a unified diff marks added (`+`). A hunk's range is
    not read as all added: a repository's `diff.interHunkContext` fuses nearby edits into one
    hunk whose range covers unchanged lines, even under `-U0`. A context line is ` `-prefixed, or
    empty under `diff.suppressBlankEmpty`. Lines outside a hunk (a file's header, `+++` included)
    count nothing."""
    numbers: list[int] = []
    branch_line: int | None = None
    for line in diff.split("\n"):
        header = _HUNK_HEADER.match(line)
        if header:
            branch_line = int(header.group(1))
        elif line.startswith("diff "):
            branch_line = None
        elif branch_line is None:
            continue
        elif line.startswith("+"):
            numbers.append(branch_line)
            branch_line += 1
        elif line.startswith(" ") or line == "":
            branch_line += 1
    return numbers

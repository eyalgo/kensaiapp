"""branch_reads.py — what a branch is measured against, asked of the shared git port.

Each read answers "no answer" where git gives none. "No answer" is a `GitError` or an `OSError`
(the folder is missing or is a file). `merge_base` also takes a `ValueError`, for a base that
starts with `-`. `branch_changes` never catches `ValueError`: a `UnicodeDecodeError` is one, and
listing no change for it would let every marker edit through where the comparison stops today.
"""

from __future__ import annotations

from pathlib import Path

from kensai.ports.git import Git, GitError

LANDING_BASE = "main"


def merge_base(repo: str, base: str, *, git: Git) -> str | None:
    """Where this branch left `base` — the commit its own edits are measured from, or `None` when
    the two share no history (a repo outside the landing convention) or git cannot answer."""
    try:
        found = git.merge_base(Path(repo), base, "HEAD")
    except (GitError, OSError, ValueError):
        return None
    if found is None:
        return None
    return found.strip() or None


def branch_changes(repo: str, ref: str, *, git: Git) -> list[tuple[str, str, str | None]]:
    """Return ``(status, old_path, new_path)`` changes with rename identity preserved, or no
    change when git cannot compare the working tree with `ref` or its listing is cut short."""
    try:
        changes = git.changed_files(Path(repo), ref)
    except (GitError, OSError):
        return []
    return changes or []


def checked_out_branch(repo: str, *, git: Git) -> str | None:
    """The checked-out branch name, or ``None`` for a detached head or when git cannot answer."""
    try:
        return git.current_branch(Path(repo))
    except (GitError, OSError):
        return None

"""ref_reads.py — what the merge and advance operations ask of git about refs, on the shared port.

Each read answers "no answer" where git gives none: nothing, no, or the id it was given, and never
an exception. `rev` and `current_branch` are the package's own reads, `resolved_commit` and
`checked_out_branch`, under the names the operations use. The three reads written here catch
`GitError` and `ValueError` only, so a git program that is not there still raises.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.branch_reads import checked_out_branch
from kensai.domain.commit_builder.marker_at_ref import resolved_commit
from kensai.ports.git import Git, GitError

rev = resolved_commit
current_branch = checked_out_branch


def merge_in_progress(repo: str, *, git: Git) -> bool:
    """Whether `repo` is mid-merge — `MERGE_HEAD` resolves. True after a
    `git merge --no-commit` that conflicted (or that succeeded but was left
    uncommitted); false otherwise, including when a merge failed for a
    reason that never touched the working tree (an unknown branch, for
    instance). Consulted so a conflicted `--bump` merge can be *resumed* by
    re-running the identical `commit_builder.py merge` command, rather than
    re-attempting a merge git will itself refuse ("you have not concluded
    your merge").

    It answers about the *repository*, never about this invocation — it
    cannot tell a merge this command started from one someone else left
    behind, which is why the resume path checks `MERGE_HEAD` against the
    branch it was asked to merge before finishing anything."""
    return rev(repo, "MERGE_HEAD", git=git) is not None


def is_ancestor(repo: str, ancestor: str, descendant: str, *, git: Git) -> bool:
    """Whether `ancestor` is `descendant` itself or an ancestor of it. Git treats a commit as its
    own ancestor for this check, so equality needs no separate comparison. An ancestry git
    cannot answer reads as "not an ancestor"."""
    try:
        return git.is_ancestor(Path(repo), ancestor, descendant)
    except (GitError, ValueError):
        return False


def short_sha(repo: str, rev: str, *, git: Git) -> str:
    """`rev`'s abbreviated form, for the nothing-to-take message, or "" when git cannot give it."""
    try:
        return git.short_id(Path(repo), rev)
    except (GitError, ValueError):
        return ""


def merge_head_line(repo: str, merge_head: str, *, git: Git) -> str:
    """The `%h %s` line of the commit a merge in progress is merging, for the refusals that name
    it, or the full id `merge_head` when git cannot show the commit on one line."""
    try:
        return git.one_line_log(Path(repo), merge_head) or merge_head
    except (GitError, ValueError):
        return merge_head

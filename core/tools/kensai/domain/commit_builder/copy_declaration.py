"""copy_declaration.py — the copy sources a branch declares with `--copied-from`.

A declaration is kept in git's configuration, asked through the shared git port. "Is a git
repository" is `git_path` for `HEAD`, with a `GitError` or an `OSError` (the folder is missing or
is a file) read as "it is not". Reading the declarations takes the same two as "none declared".
Recording one lets a `GitError` through: uncaught, it ends the call with exit code 1 and git's own
reason on standard error, before anything is staged.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from kensai.domain.commit_builder.branch_reads import LANDING_BASE, checked_out_branch
from kensai.domain.commit_builder.marker_at_ref import resolved_commit
from kensai.ports.git import Git, GitError
from kensai.ports.referent_tree import ReferentTree


def _copy_source_key(branch: str) -> str:
    """The per-branch git config key holding the branch's declared copy sources. Git drops the
    ``branch.<name>`` section when the branch is deleted, and every worktree of the repository
    shares it."""
    return f"branch.{branch}.kensaiappCopySource"


def declared_copy_sources(
    repo: str, branch: str | None, *, git: Git
) -> list[tuple[str, str]]:
    """The ``(source_repo, commit_sha)`` pairs declared against `branch`; empty on a detached
    head. Each entry is stored ``<sha> <abs repo>``, the sha first so a path holding spaces
    survives a split on the first space."""
    if branch is None:
        return []
    try:
        stored = git.config_values(Path(repo), _copy_source_key(branch))
    except (GitError, OSError):
        return []
    pairs: list[tuple[str, str]] = []
    for entry in stored:
        commit_sha, _, source_repo = entry.partition(" ")
        pairs.append((source_repo, commit_sha))
    return pairs


def record_copy_sources(
    repo: str, branch: str, sources: Sequence[tuple[str, str]], *, git: Git
) -> None:
    """Record each pair against `branch`, once — a pair already recorded adds nothing. A record
    git refuses raises `GitError`, which carries git's own reason."""
    recorded = declared_copy_sources(repo, branch, git=git)
    for source_repo, commit_sha in sources:
        if (source_repo, commit_sha) in recorded:
            continue
        git.add_config_value(Path(repo), _copy_source_key(branch), f"{commit_sha} {source_repo}")
        recorded.append((source_repo, commit_sha))


def _copy_declaration_refusal(reason_lines: Sequence[str], ways_out: str) -> str:
    return "\n".join([
        *reason_lines,
        "Nothing was staged and nothing was recorded.",
        f"Ways out: {ways_out}",
    ])


def _copy_unresolvable_refusal(repo_arg: str, revision: str, reason: str, ways_out: str) -> str:
    return _copy_declaration_refusal(
        [
            "commit_builder: refusing to commit — "
            f"--copied-from '{repo_arg}' '{revision}' does not resolve.",
            reason,
        ],
        ways_out,
    )


def _is_git_repository(folder: str, *, git: Git) -> bool:
    try:
        git.git_path(Path(folder), "HEAD")
    except (GitError, OSError):
        return False
    return True


def resolve_copy_declaration(
    repo: str, declared: Sequence[Sequence[str]], *, git: Git, files: ReferentTree
) -> tuple[list[tuple[str, str]], str | None]:
    """Resolve each ``--copied-from <repo> <revision>`` pair to an absolute repository path and
    the full commit sha, or the refusal text for the first thing that cannot be declared.

    A declaration needs a branch to live on that the marker guard also judges: a detached head
    has none, and the guard does not run on the landing branch.
    """
    branch = checked_out_branch(repo, git=git)
    if branch is None:
        return [], _copy_declaration_refusal(
            [
                "commit_builder: refusing to commit — --copied-from needs a branch, "
                "and HEAD is detached.",
                "A declaration is recorded against the checked-out branch, so with no branch "
                "it would apply to no commit.",
            ],
            "check out the branch that will carry the copy, then run the command again.",
        )
    if branch == LANDING_BASE:
        return [], _copy_declaration_refusal(
            [
                f"commit_builder: refusing to commit — --copied-from is declared on {branch}.",
                "The marker guard does not run on main, so a declaration there would change "
                "nothing.",
            ],
            "drop --copied-from, because commits on main are not checked against it, or make "
            "the copy on a feature branch and declare the source there.",
        )
    resolved: list[tuple[str, str]] = []
    for repo_arg, revision in declared:
        source_repo = str(files.resolved(Path(repo_arg)))
        if not _is_git_repository(source_repo, git=git):
            return [], _copy_unresolvable_refusal(
                repo_arg, revision, f"'{repo_arg}' is not a git repository.",
                "check the path, or give the path of the repository the file was copied from.",
            )
        commit_sha = resolved_commit(source_repo, revision, git=git)
        if commit_sha is None:
            return [], _copy_unresolvable_refusal(
                repo_arg, revision, f"'{revision}' names no commit in '{repo_arg}'.",
                "check the revision is spelled correctly and exists in that repository.",
            )
        resolved.append((source_repo, commit_sha))
    return resolved, None

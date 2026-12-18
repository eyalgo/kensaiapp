"""How a `commit` call ended, said through the `Terminal` it is handed.

`commit_and_report` runs the commit and shows git's output; `_report_commit_failure` says why no
commit was made and gives the exit status. A refusal goes to the terminal's standard error with
the newline `print` would have added, and git's own text is shown exactly as git wrote it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from kensai.domain.commit_builder.git_relay import relay_runs
from kensai.domain.commit_builder.own_paths_commit import (
    CommitCall,
    CommitRefused,
    GitStepFailed,
    StagingNotPutBack,
    commit_own_paths,
)
from kensai.domain.commit_builder.refused_put_back_text import refused_put_back_message
from kensai.ports.git import Git, GitError
from kensai.ports.terminal import Terminal


def _report_commit_failure(failure: BaseException | None, *, terminal: Terminal) -> int:
    """Say why the `commit` op made no commit, and give the exit status for it."""
    if isinstance(failure, CommitRefused):
        terminal.err(failure.reason + "\n")
        return 1
    if isinstance(failure, GitStepFailed):
        relay_runs(failure.runs, terminal=terminal)
        return failure.runs[-1].exit_code
    if isinstance(failure, GitError):
        terminal.err(failure.stderr)
        return failure.exit_code
    terminal.err(f"commit_builder: {failure!r}\n")
    return 1


def commit_and_report(
    call: CommitCall,
    *,
    index_git: Git,
    marker_refusal: Callable[[], str | None],
    command: Sequence[str],
    terminal: Terminal,
) -> int:
    """Run `commit_own_paths`, relay git's output, and give the exit status.

    `command` is what ran this call, for the message that offers to run it again.
    """
    try:
        runs = commit_own_paths(call, git=index_git, marker_refusal=marker_refusal)
    except StagingNotPutBack as left:
        status = _report_commit_failure(left.__cause__, terminal=terminal)
        message = refused_put_back_message(
            left.paths, left.root, left.stderr, command, index_read=left.index_read
        )
        terminal.err(message + "\n")
        return status
    except (CommitRefused, GitStepFailed, GitError) as failure:
        return _report_commit_failure(failure, terminal=terminal)
    relay_runs(runs, terminal=terminal)
    return 0

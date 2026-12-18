"""The git steps the builder runs for a commit, and the relay of what git printed.

Each step runs on the `Git` port, which captures git's output, and the output is shown through
the `Terminal` it is handed: git's standard output on the terminal's standard output and its
standard error on the terminal's standard error, in the order the runs were made.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from kensai.ports.git import Git
from kensai.ports.process_runner import Completed
from kensai.ports.terminal import Terminal


def relay_runs(runs: Sequence[Completed], *, terminal: Terminal) -> None:
    """Show what each captured git run printed, in the order the runs were made."""
    for run in runs:
        terminal.out(run.stdout)
        terminal.err(run.stderr)


def run_git_add(repo: str, paths: list[str], *, git: Git, terminal: Terminal) -> int:
    """Stage additions/modifications through the port, which runs `git -C <repo> add` — the `-C`
    form, never `cd <repo> && git add`. A `cd <dir> && git ...` compound trips the harness's
    "cd-then-git can run untrusted hooks" guard and halts an autonomous run; `git -C` does not."""
    if not paths:
        return 0
    completed = git.stage_additions(Path(repo), paths)
    relay_runs([completed], terminal=terminal)
    return completed.exit_code


def run_git_commit(
    repo: str, message: str, verbatim: bool = False, *, git: Git, terminal: Terminal
) -> int:
    """Record what is staged with `message`, running the hooks, and give git's exit status."""
    completed = git.commit_staged(Path(repo), message, verbatim=verbatim)
    relay_runs([completed], terminal=terminal)
    return completed.exit_code

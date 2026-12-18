"""Word what a caller can do when git refuses to put back a failed call's own staging."""

from __future__ import annotations

import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class _ListedWording:
    """The two sentences that depend on whether the listed paths are known to be staged."""

    head: str
    whole_index_warning: str


_READ_BACK = _ListedWording(
    head=(
        "commit_builder: no commit was made, and this call could not put back its own staging. "
        "These paths still hold what this call staged:"
    ),
    whole_index_warning=(
        "Until one is followed, a commit that takes the whole index of this repository takes "
        "the listed paths too."
    ),
)
_NOT_READ_BACK = _ListedWording(
    head=(
        "commit_builder: no commit was made, and this call could not put back its own staging, "
        "because it could not read this repository's index back. It is not known which of the "
        "paths below still hold what this call staged. They are the paths this call declared "
        "with --rm and --add:"
    ),
    whole_index_warning=(
        "Until one is followed, a commit that takes the whole index of this repository can take "
        "what this call staged for any of the listed paths."
    ),
)


def refused_put_back_message(
    paths: Sequence[str],
    root: Path,
    git_refusal: str,
    command: Sequence[str],
    *,
    index_read: bool,
) -> str:
    """Say no commit was made and quote git, with one of three shapes around that.

    With no path, nothing more is said and no command is offered. With paths and `index_read`,
    they are named as still holding the call's staging. With paths and no `index_read`, they are
    named as the values the call declared, whose staging is not known. Both shapes that list paths
    offer to unstage them or to commit them.

    `paths` are relative to `root`, and `command` is the whole command that ran the call.
    """
    refusal = f"git refused the put-back with: {git_refusal.removesuffix(chr(10))}"
    # A `reset` naming no path unstages the whole shared index, other sessions' staging included.
    if not paths:
        return "\n".join([_head_listing_nothing(index_read), refusal])
    wording = _READ_BACK if index_read else _NOT_READ_BACK
    return "\n".join([
        wording.head,
        *(f"  {path}" for path in paths),
        refusal,
        *_two_ways(_unstage_command(paths, root), shlex.join(command)),
        wording.whole_index_warning,
        "Run each command from the folder this call ran in.",
    ])


def _head_listing_nothing(index_read: bool) -> str:
    if index_read:
        return "commit_builder: no commit was made."
    return (
        "commit_builder: no commit was made, and this call could not read this repository's "
        "index back."
    )


def _unstage_command(paths: Sequence[str], root: Path) -> str:
    # `--literal-pathspecs` keeps git from reading a path as a glob, and `reset` works on a branch
    # with no commit, where `restore --staged` cannot resolve `HEAD`.
    return shlex.join(
        ["git", "--literal-pathspecs", "-C", str(root), "reset", "-q", "--", *paths]
    )


def _two_ways(unstage_command: str, call_command: str) -> list[str]:
    # Each command starts a printed line of its own and shares it with no prose, so a reader can
    # copy one that spans several lines: it ends where its shell quoting closes.
    return [
        "To unstage the listed paths, run this command. It changes no file in the working tree, "
        "so a file this call removed stays removed.",
        unstage_command,
        "To commit the listed paths, run these two commands, which commit them only once "
        "whatever stopped this call no longer stops it. The first unstages them, and the second "
        "runs this call again, which meets the same guards and hooks as this call did.",
        unstage_command,
        call_command,
        "The second command stages the listed paths from the working tree, so leave those files "
        "as they are until it finishes.",
        "Once git can read and write this repository's index again, follow one of the two ways "
        "above before anything else commits in this repository.",
    ]

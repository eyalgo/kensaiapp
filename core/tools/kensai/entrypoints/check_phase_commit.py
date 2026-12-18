#!/usr/bin/env python3
"""Refuse a developer commit whose phase prompt the run was never handed.

WHY THIS EXISTS: a launched developer run can commit a task, a deferral, a pause or its close
without ever having asked for the prompt of that phase. The program that hands the prompts out logs
each one in the run's ledger, so the `commit-msg` git hook asks this check, which reads the ledger
and refuses the commit when its phase is not there. Every commit the builder makes passes through
that hook, on every provider.

Usage: `check_phase_commit.py <message file>`, the path git hands a commit-msg hook. Exit 1 prints one
line on stderr and no commit is made; exit 0 is silent. The check acts only when
`KENSAIAPP_PHASE_LEDGER` is set, the operation is not a merge, and the message carries
`Role: Developer`.

`main` is the composition root: the file reader, the merge detection and the stream are handed to
it, and `cli` is the one place the real ones are built.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from chain_development import (  # noqa: E402
    _DEFERRED_SUFFIX,
    _MARKER_SUBJECT,
    _PAUSE_SUBJECT,
    _TASK_COMMIT,
    DiskReader,
)

from kensai.domain.phase_ledger import read_ledger  # noqa: E402
from kensai.domain.phase_prompts import CommitKind, required_phase  # noqa: E402

__version__ = "1.0.0"

LEDGER_VARIABLE = "KENSAIAPP_PHASE_LEDGER"
_DEVELOPER_ROLE = "Role: Developer"
_SUBJECT_LEAD = "developer:"

_REFUSALS = {
    CommitKind.TASK: (
        "phase_prompt: refused commit — a task commit needs the build prompt, "
        "which this run was never handed"
    ),
    CommitKind.DEFERRAL: (
        "phase_prompt: refused commit — a deferral commit needs the deferral prompt, "
        "which this run was never handed"
    ),
    CommitKind.PAUSE: (
        "phase_prompt: refused commit — a pause commit needs the pause prompt, "
        "which this run was never handed"
    ),
    CommitKind.CLOSE: (
        "phase_prompt: refused commit — a closing commit needs the close prompt, "
        "which this run was never handed"
    ),
}


def subject_of(message: str) -> str:
    """The message's subject: its first line that is neither blank nor a git comment."""
    for line in message.splitlines():
        if line.strip() and not line.startswith("#"):
            return line.strip()
    return ""


def classify(subject: str) -> CommitKind | None:
    """The developer commit kind a subject names, read with the chain's own patterns, or `None`
    for any other subject."""
    task = _TASK_COMMIT.match(subject)
    if task:
        deferred = DiskReader._last_suffix(task.group(2)) == _DEFERRED_SUFFIX
        return CommitKind.DEFERRAL if deferred else CommitKind.TASK
    if not subject.startswith(_SUBJECT_LEAD):
        return None
    if _MARKER_SUBJECT in subject:
        return CommitKind.CLOSE
    if _PAUSE_SUBJECT.search(subject):
        return CommitKind.PAUSE
    return None


def _is_developer(message: str) -> bool:
    return any(line.strip() == _DEVELOPER_ROLE for line in message.splitlines())


def main(
    argv: Sequence[str],
    environ: Mapping[str, str],
    *,
    read_text: Callable[[str], str | None],
    is_merge: Callable[[], bool],
    stderr: TextIO,
) -> int:
    """The check's whole behaviour. `read_text` returns a file's text, or `None` when it cannot be
    read; `is_merge` says whether a merge is in progress."""
    ledger_path = environ.get(LEDGER_VARIABLE)
    if not ledger_path or not argv:
        return 0
    message = read_text(argv[0])
    if message is None or not _is_developer(message) or is_merge():
        return 0
    kind = classify(subject_of(message))
    if kind is None:
        return 0
    handed = read_ledger(read_text(ledger_path) or "").handed
    if required_phase(kind).value in handed:
        return 0
    print(_REFUSALS[kind], file=stderr)
    return 1


def read_file_text(path: str) -> str | None:
    """A file's text, or `None` when it cannot be read."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def merge_in_progress() -> bool:
    """Whether git is in the middle of a merge, as `verify_commit_msg.py` detects it."""
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def cli() -> int:
    """The one place the real collaborators are built."""
    return main(
        sys.argv[1:],
        os.environ,
        read_text=read_file_text,
        is_merge=merge_in_progress,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(cli())

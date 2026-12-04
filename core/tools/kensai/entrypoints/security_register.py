#!/usr/bin/env python3
"""The security register command: one commit's security reports, by NIST SSDF control.

Run from the instance root as
`core/tools/locked_python.sh core/tools/kensai/entrypoints/security_register.py <commit>`.

`run` prints the register of the commit it is given on standard output and returns 0. A run that
cannot print one writes a single line naming the cause on standard error, nothing on standard
output, and returns 1, or 2 for a command line it cannot parse. It writes no file. `main` builds
the real adapters and hands them to `run`. The register itself is `kensai.domain.evidence_register`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, NoReturn, TextIO

# The register is read out of a checkout it must leave as it found it, so importing `kensai` below
# writes no `__pycache__` into it.
sys.dont_write_bytecode = True

# The command runs this file as a script, which puts only this file's folder on the path. The
# folder that holds `kensai` is added from the file's own place, so the repository's core and a
# pinned copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.adapters.tree_reader import DiskTreeReader  # noqa: E402
from kensai.domain.evidence_register import (  # noqa: E402
    gather_acceptance_records,
    gather_reports,
    judged_date,
    render_register,
)
from kensai.domain.ssdf_catalogue import (  # noqa: E402
    Catalogue,
    CatalogueError,
    parse_catalogue,
)
from kensai.ports.git import Git, GitError  # noqa: E402
from kensai.ports.tree_reader import TreeReader  # noqa: E402

_TOOL = "security_register"
_CATALOGUE_NAME = "ssdf_catalogue.toml"
_REFUSED = 1
_UNPARSEABLE = 2

_DESCRIPTION = (
    "Print one commit's security evidence register: every security-report.md the commit holds, "
    "listed under each NIST SSDF control that one of its checks is evidence of. After those "
    "lists, the register lists every line the reports leave under ## Left for the PM as "
    "accepted, lapsed or not accepted. That state comes from the acceptance records the commit "
    "holds, judged on the commit's own committer date in UTC, and "
    "core/tools/acceptance_records.md says how a record is written. The reports and the records "
    "are read from the commit, never from the working tree, and the tool changes nothing in the "
    "repository. The catalogue of controls is read as this checkout holds it. Run the tool from "
    "inside the repository it reads."
)
_COMMIT_HELP = (
    "the commit to read: a full or short hash, a branch name, or any other name git resolves to "
    "a commit"
)

_COMMAND_LINE_UNREAD = (
    "the command line could not be read, so no register is printed: {message}. "
    "The help, printed by --help, says how the tool is used."
)
_NO_GIT = "no git program was found on PATH, so no register is printed."
_NO_WORK_TREE = (
    "git could not find a work tree holding {folder}, so no register is printed. "
    "Run the tool from inside the repository whose reports it reads. {error}"
)
_NO_COMMIT = '"{commit}" names no commit in the repository at {top}, so no register is printed.'
_CATALOGUE_UNREAD = "the catalogue {path} could not be read, so no register is printed: {reason}"
_CATALOGUE_UNUSABLE = "the catalogue {path} cannot be used, so no register is printed. {cause}"
_REPORTS_UNREAD = (
    "git could not read the reports of commit {commit_id}, so no register is printed. {error}"
)
_RECORDS_UNREAD = (
    "git could not read the acceptance records of commit {commit_id}, so no register is "
    "printed. {error}"
)
_DATE_UNREAD = (
    "git could not read the committer date of commit {commit_id}, so no register is printed. "
    "{error}"
)


class _Refusal(Exception):
    """A run that prints no register: the line saying why, and the status it exits with."""

    def __init__(self, message: str, status: int = _REFUSED) -> None:
        super().__init__(message)
        self.status = status


class _HelpPrinted(Exception):
    """The parser answered a request for the help, which ends the run."""


class _Parser(argparse.ArgumentParser):
    """The command line's parser: its help goes to the stream it is handed, and it never writes
    a rejection of its own or exits the process."""

    def __init__(self, *, stdout: BinaryIO) -> None:
        super().__init__(prog=f"{_TOOL}.py", description=_DESCRIPTION, allow_abbrev=False)
        self._stdout = stdout
        self.add_argument("commit", help=_COMMIT_HELP)

    def print_help(self, file: TextIO | None = None) -> None:
        self._stdout.write(self.format_help().encode("utf-8"))

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        # Only the help action ends a run this way: a rejection goes through `error`.
        raise _HelpPrinted

    def error(self, message: str) -> NoReturn:
        raise _Refusal(_COMMAND_LINE_UNREAD.format(message=message), _UNPARSEABLE)


def run(
    argv: list[str],
    *,
    git: Git,
    tree_reader: TreeReader,
    cwd: Path,
    catalogue: Path,
    stdout: BinaryIO,
    stderr: TextIO,
) -> int:
    """Print the register of the commit `argv` names, read from the repository `cwd` sits in.

    `catalogue` is the catalogue file. The register is written to `stdout` whole, in one write, or
    not at all. Return 0, or the status of a refusal, whose one line goes to `stderr`.
    """
    try:
        commit = _Parser(stdout=stdout).parse_args(argv).commit
        register = _register(commit, git=git, tree_reader=tree_reader, cwd=cwd, path=catalogue)
    except _HelpPrinted:
        return 0
    except _Refusal as refusal:
        _write_refusal(str(refusal), stderr)
        return refusal.status
    stdout.write(register.encode("utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    program = shutil.which("git")
    if program is None:
        _write_refusal(_NO_GIT, sys.stderr)
        return _REFUSED
    # A replace ref in one checkout would change what is read for a commit.
    environment = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}
    git = CommandLineGit(
        runner=SubprocessRunner(), program=Path(program).absolute(), env=environment
    )
    try:
        status = run(
            sys.argv[1:] if argv is None else argv,
            git=git,
            tree_reader=DiskTreeReader(),
            cwd=Path.cwd(),
            catalogue=Path(__file__).resolve().with_name(_CATALOGUE_NAME),
            stdout=sys.stdout.buffer,
            stderr=sys.stderr,
        )
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader closed the pipe. Standard output is pointed at nothing, so the flush Python
        # makes on exit does not raise a second time.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return _REFUSED
    return status


def _register(
    commit: str, *, git: Git, tree_reader: TreeReader, cwd: Path, path: Path
) -> str:
    """Return the register of `commit`; raise `_Refusal` at the first cause that stops it."""
    try:
        top = git.top_level(cwd)
    except (GitError, OSError) as error:
        raise _Refusal(_NO_WORK_TREE.format(folder=cwd, error=_collapsed(error))) from error
    try:
        commit_id = _resolve_commit(commit, top, git=git)
    except (GitError, ValueError) as error:
        raise _Refusal(_NO_COMMIT.format(commit=commit, top=top)) from error
    catalogue = _read_catalogue(path, tree_reader=tree_reader)
    with _refusing(_REPORTS_UNREAD, commit_id):
        reports = gather_reports(top, commit_id, git=git)
    with _refusing(_RECORDS_UNREAD, commit_id):
        records = gather_acceptance_records(top, commit_id, git=git)
    with _refusing(_DATE_UNREAD, commit_id):
        judged_on = judged_date(top, commit_id, git=git)
    return render_register(commit_id, catalogue, reports, records=records, judged_on=judged_on)


@contextmanager
def _refusing(message: str, commit_id: str) -> Iterator[None]:
    """Turn a failure of git inside the block into the refusal `message` words."""
    try:
        yield
    except (GitError, OSError) as error:
        raise _Refusal(message.format(commit_id=commit_id, error=_collapsed(error))) from error


def _resolve_commit(commit: str, top: Path, *, git: Git) -> str:
    """Return the object id of the commit `commit` names; `GitError` or `ValueError` when none."""
    # `:/<text>` searches the commit messages, and a suffix would become part of the text.
    if commit.startswith(":/"):
        commit = git.rev_parse(top, commit)
    return git.rev_parse(top, f"{commit}^{{commit}}")


def _read_catalogue(path: Path, *, tree_reader: TreeReader) -> Catalogue:
    try:
        return parse_catalogue(tree_reader.read_bytes(path))
    except OSError as error:
        reason = error.strerror or str(error)
        raise _Refusal(_CATALOGUE_UNREAD.format(path=path, reason=reason)) from error
    except CatalogueError as error:
        raise _Refusal(_CATALOGUE_UNUSABLE.format(path=path, cause=error)) from error


def _collapsed(error: Exception) -> str:
    """An error's text with every run of whitespace, line breaks included, as one space."""
    return " ".join(str(error).split())


def _write_refusal(message: str, stderr: TextIO) -> None:
    # What a message quotes may hold a line break; spaces and tabs stay as they were given.
    print(f"{_TOOL}: {' '.join(message.splitlines())}", file=stderr)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

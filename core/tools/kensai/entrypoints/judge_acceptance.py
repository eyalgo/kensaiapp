#!/usr/bin/env python3
"""The judging command: whether one file is an acceptance record the register would take.

Run as `core/tools/locked_python.sh core/tools/kensai/entrypoints/judge_acceptance.py <record>`.

`run` prints the line of a record that is taken on standard output and returns 0. Anything else
writes on standard error, nothing on standard output, and returns 1, or 2 for a command line it
cannot parse. It writes no file and reaches no git, so it works outside any repository. `main`
builds the real reader and hands it to `run`. The judgement is `kensai.domain.acceptance_record`.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import BinaryIO, NoReturn, TextIO

# A run changes no file, so importing `kensai` below writes no `__pycache__`.
sys.dont_write_bytecode = True

# The command runs this file as a script, which puts only this file's folder on the path. The
# folder that holds `kensai` is added from the file's own place, so the repository's core and a
# pinned copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.tree_reader import DiskTreeReader  # noqa: E402
from kensai.domain.acceptance_record import (  # noqa: E402
    AcceptanceRecord,
    NotARecord,
    judge_record,
)
from kensai.ports.tree_reader import TreeReader  # noqa: E402

_TOOL = "judge_acceptance"
_TAKEN_STATUS = 0
_REFUSED = 1
_UNPARSEABLE = 2
# What `str.splitlines` cuts at, a carriage return and its line feed counting once.
_LINE_BREAK = re.compile("\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85  ]")

_DESCRIPTION = (
    "Judge one acceptance record: a file in which a person accepts one line that a "
    "security-report.md leaves under ## Left for the PM. A record the tool takes prints one line "
    "on standard output, naming the line it accepts, who accepted it, when and until when, and "
    "the tool exits 0. A record it refuses prints one line on standard error for each thing to "
    "fix, and the tool exits 1. A path that holds no record prints one line on standard error "
    "naming the cause, and the tool exits 1. The tool judges the record's own values only. It "
    "does not look for the report or the line the record names, and it changes no file. Where "
    "records live and how one is written is stated in core/tools/acceptance_records.md."
)
_RECORD_HELP = "the path of the record file: absolute, or from the folder the tool is run in"

_TAKEN = "{record}: taken — line {line} of {report}, accepted by {who} on {when}, until {until}"
_REFUSAL = "{record}: refused — {phrase}"
_NO_FILE = "{record}: not a record — no file is at this path"
_A_FOLDER = "{record}: not a record — this path is a folder, not a file"
_UNREAD = "{record}: not judged — this path could not be read: {reason}"
_NOT_A_RECORD = {
    NotARecord.NOT_UTF8: "{record}: not a record — " + NotARecord.NOT_UTF8.value,
    NotARecord.NOT_IN_FORM: (
        "{record}: not a record — " + NotARecord.NOT_IN_FORM.value + ". Every line that is not "
        "blank and not a # note is who:, when:, until:, report: or line: with its value, and no "
        "key is written twice."
    ),
}
_COMMAND_LINE_UNREAD = (
    "{tool}: the command line could not be read, so no record is judged: {message}. "
    "The help, printed by --help, says how the tool is used."
)


class _NotTaken(Exception):
    """A run that takes no record: the lines saying why, and the status it exits with."""

    def __init__(self, *lines: str, status: int = _REFUSED) -> None:
        super().__init__(*lines)
        self.lines = lines
        self.status = status


class _HelpPrinted(Exception):
    """The parser answered a request for the help, which ends the run."""


class _Parser(argparse.ArgumentParser):
    """The command line's parser: its help goes to the stream it is handed, and it never writes
    a rejection of its own or exits the process."""

    def __init__(self, *, stdout: BinaryIO) -> None:
        super().__init__(prog=f"{_TOOL}.py", description=_DESCRIPTION, allow_abbrev=False)
        self._stdout = stdout
        self.add_argument("record", help=_RECORD_HELP)

    def print_help(self, file: TextIO | None = None) -> None:
        self._stdout.write(self.format_help().encode("utf-8"))

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        # Only the help action ends a run this way: a rejection goes through `error`.
        raise _HelpPrinted

    def error(self, message: str) -> NoReturn:
        line = _COMMAND_LINE_UNREAD.format(tool=_TOOL, message=_one_line(message))
        raise _NotTaken(line, status=_UNPARSEABLE)


def run(
    argv: list[str], *, tree_reader: TreeReader, cwd: Path, stdout: BinaryIO, stderr: TextIO
) -> int:
    """Judge the record `argv` names, a relative path being read from `cwd`.

    A record that is taken writes its one line to `stdout` and returns 0. Anything else writes its
    lines to `stderr` and returns the status of the failure.
    """
    try:
        given = _Parser(stdout=stdout).parse_args(argv).record
        record = _taken_record(given, tree_reader=tree_reader, cwd=cwd)
    except _HelpPrinted:
        return _TAKEN_STATUS
    except _NotTaken as failure:
        for line in failure.lines:
            print(line, file=stderr)
        return failure.status
    line = _TAKEN.format(
        record=_one_line(given),
        line=record.line,
        report=_one_line(record.report),
        who=" ".join(record.who.split()),
        when=record.when.isoformat(),
        until=record.until.isoformat(),
    )
    # A path's byte that is not UTF-8 arrives as a lone surrogate and is written back as it was.
    stdout.write(f"{line}\n".encode("utf-8", "surrogateescape"))
    return _TAKEN_STATUS


def main(argv: list[str] | None = None) -> int:
    # The lines are the same bytes under every locale.
    sys.stderr.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        status = run(
            sys.argv[1:] if argv is None else argv,
            tree_reader=DiskTreeReader(),
            cwd=Path.cwd(),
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


def _taken_record(given: str, *, tree_reader: TreeReader, cwd: Path) -> AcceptanceRecord:
    """Return the record at `given`; raise `_NotTaken` when there is none to take."""
    record = _one_line(given)
    try:
        content = tree_reader.read_bytes(cwd / given)
    except FileNotFoundError as error:
        raise _NotTaken(_NO_FILE.format(record=record)) from error
    except IsADirectoryError as error:
        raise _NotTaken(_A_FOLDER.format(record=record)) from error
    except OSError as error:
        reason = " ".join((error.strerror or str(error)).split())
        raise _NotTaken(_UNREAD.format(record=record, reason=reason)) from error
    judgement = judge_record(content)
    if judgement.not_a_record is not None:
        raise _NotTaken(_NOT_A_RECORD[judgement.not_a_record].format(record=record))
    if judgement.record is None:
        raise _NotTaken(
            *(_REFUSAL.format(record=record, phrase=phrase) for phrase in judgement.refusals)
        )
    return judgement.record


def _one_line(text: str) -> str:
    """`text` with each line break in it as a space."""
    return _LINE_BREAK.sub(" ", text)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

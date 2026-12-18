"""The bookkeeping command line and its composition root.

`run` turns one command line into one bookkeeping job's printed outcome, over the `Bookkeeping`
it is handed. `build_bookkeeping` is the one place the real ports are built, and `main` hands
the process's own streams to `run`.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from kensai.adapters.security_bookkeeping import Advisories, Clock, Files
from kensai.domain.bookkeeping_jobs import Bookkeeping
from kensai.domain.bookkeeping_shared import MESSAGE_PREFIX, BookkeepingRefusal, Outcome, Reader

__all__ = [
    "ADVISORY_SERVICE_BASE_URL",
    "SUBCOMMANDS",
    "TOOL_DESCRIPTION",
    "build_bookkeeping",
    "build_parser",
    "main",
    "run",
]

ADVISORY_SERVICE_BASE_URL = "https://api.osv.dev/v1/vulns/"


class _UsageExit(Exception):
    """The parser finished the run itself: a help request (status 0) or a rejected argument
    (status 2)."""

    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    """An argument parser that writes to the streams it is handed and never exits the process."""

    def __init__(self, *args, streams: tuple[TextIO, TextIO], **kwargs) -> None:
        self._streams = streams
        super().__init__(*args, **kwargs)

    @property
    def streams(self) -> tuple[TextIO, TextIO]:
        return self._streams

    def _print_message(self, message: str, file=None) -> None:
        if message:
            out, err = self._streams
            (err if file is sys.stderr else out).write(message)

    def exit(self, status: int = 0, message: str | None = None):
        if message:
            self._print_message(message, sys.stderr)
        raise _UsageExit(status)


Handler = Callable[[Bookkeeping, argparse.Namespace], Outcome]


@dataclass(frozen=True)
class _Subcommand:
    name: str
    help: str
    add_arguments: Callable[[_Parser], None]
    handler: Handler


_READER_NAMES = ", ".join(reader.value for reader in Reader)


def _reader_named(text: str) -> Reader:
    try:
        return Reader(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not one of {_READER_NAMES}.") from None


def _add_normalise_arguments(parser: _Parser) -> None:
    parser.add_argument(
        "--stdout", required=True, help="the file holding the audit's or the scan's standard output"
    )
    parser.add_argument(
        "--stderr", required=True, help="the file holding the audit's or the scan's standard error"
    )
    parser.add_argument(
        "--from", dest="reader", type=_reader_named, default=Reader.UV_AUDIT,
        metavar="{" + ",".join(reader.value for reader in Reader) + "}",
        help="which program printed the two streams: uv-audit for uv's audit, osv-scanner for "
        "an osv-scanner scan, cargo-audit for a cargo audit run with --json (default: uv-audit)",
    )


def _run_normalise(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    return bookkeeping.normalise(args.stdout, args.stderr, args.reader)


def _add_check_verdict_arguments(parser: _Parser) -> None:
    parser.add_argument("--report", required=True, help="the report to check")


def _run_check_verdict(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    return bookkeeping.check_verdict(args.report)


_RECORD_HELP = (
    "the record's path, read for the advisory's renewals (a missing file is read as an empty "
    "record)"
)


_WINDOW_HELP = (
    "one severity's window, written Severity=days; give it once for each severity the NFDR "
    "names (default: 7 days for Critical and unscored, 30 for High, Medium and Low)"
)


def _add_lapse_date_arguments(parser: _Parser) -> None:
    parser.add_argument(
        "--entry", required=True, help="one entry of normalise's list, as JSON text"
    )
    parser.add_argument("--record", help=_RECORD_HELP)
    parser.add_argument("--window", action="append", help=_WINDOW_HELP)


def _run_lapse_date(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    return bookkeeping.lapse_date(args.entry, args.record, args.window)


_WRITE_RECORD_FORMS = (
    ("entry", "add an entry for an advisory the record does not hold yet"),
    ("renewal", "add a renewal under an entry the record holds"),
)
_WRITE_RECORD_PATH_HELP = {
    "entry": "the record's path; a missing file is created with the entry",
    "renewal": "the record's path; it must already hold the advisory's entry",
}


def _add_write_record_arguments(parser: _Parser) -> None:
    forms = parser.add_subparsers(dest="form", required=True, parser_class=_Parser)
    for name, form_help in _WRITE_RECORD_FORMS:
        form = forms.add_parser(name, help=form_help, description=form_help,
                                streams=parser.streams)
        form.add_argument("--record", required=True, help=_WRITE_RECORD_PATH_HELP[name])
        form.add_argument(
            "--advisory", required=True, help="the advisory's id, as normalise prints it"
        )
        if name == "entry":
            form.add_argument(
                "--distribution", required=True,
                help="the dependency the advisory is published against",
            )
            form.add_argument(
                "--published", required=True, help="the advisory's publication date, YYYY-MM-DD"
            )
            form.add_argument(
                "--reason", required=True,
                help="the reason the entry stands, written as given",
            )
        else:
            form.add_argument("--on", required=True, help="the renewal's date, YYYY-MM-DD")
            form.add_argument(
                "--reason", required=True,
                help="the reason the renewal stands, written as given",
            )


def _run_write_record(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    if args.form == "entry":
        return bookkeeping.write_entry(
            args.record, args.advisory, args.distribution, args.published, args.reason
        )
    return bookkeeping.write_renewal(args.record, args.advisory, args.on, args.reason)


def _add_find_lapsed_arguments(parser: _Parser) -> None:
    parser.add_argument("--record", required=True, help=_RECORD_HELP)
    parser.add_argument("--list", required=True, help="the file holding normalise's output")
    parser.add_argument("--window", action="append", help=_WINDOW_HELP)
    parser.add_argument(
        "--date",
        help="the date to compare against, YYYY-MM-DD (default: today on this machine's calendar)",
    )


def _run_find_lapsed(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    return bookkeeping.find_lapsed(args.record, args.list, args.window, args.date)


_UPKEEP_CELL_OPTIONS = (
    ("task", "the Task cell"),
    ("rule", "the Rule it serves cell; a row whose cell is the same is replaced"),
    ("cadence", "the Cadence cell"),
    ("last-done", "the Last done cell"),
    ("next-due", "the Next due cell"),
    ("reminds", "the What reminds the owner cell"),
)


def _add_write_upkeep_arguments(parser: _Parser) -> None:
    parser.add_argument(
        "--register", required=True,
        help="the upkeep register's path; a missing file is created with the row",
    )
    for option, option_help in _UPKEEP_CELL_OPTIONS:
        parser.add_argument(f"--{option}", required=True, help=option_help)


def _run_write_upkeep(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    cells = {option: getattr(args, option.replace("-", "_")) for option, _ in _UPKEEP_CELL_OPTIONS}
    return bookkeeping.write_upkeep(args.register, cells)


def _add_read_record_arguments(parser: _Parser) -> None:
    parser.add_argument("--record", required=True, help=_RECORD_HELP)


def _run_read_record(bookkeeping: Bookkeeping, args: argparse.Namespace) -> Outcome:
    return bookkeeping.read_record(args.record)


SUBCOMMANDS: tuple[_Subcommand, ...] = (
    _Subcommand(
        "normalise",
        "read the output of uv's audit, an osv-scanner scan or a cargo audit, and print the "
        "advisories as one JSON list",
        _add_normalise_arguments,
        _run_normalise,
    ),
    _Subcommand(
        "lapse-date",
        "print the date one advisory's window lapses",
        _add_lapse_date_arguments,
        _run_lapse_date,
    ),
    _Subcommand(
        "write-record",
        "add an entry or a renewal to the record",
        _add_write_record_arguments,
        _run_write_record,
    ),
    _Subcommand(
        "find-lapsed",
        "sort the record's entries into lapsed, holding and unreported",
        _add_find_lapsed_arguments,
        _run_find_lapsed,
    ),
    _Subcommand(
        "write-upkeep",
        "write one row of the upkeep register, or replace the row that serves the same rule",
        _add_write_upkeep_arguments,
        _run_write_upkeep,
    ),
    _Subcommand(
        "read-record",
        "print the record's entries and their renewals as JSON",
        _add_read_record_arguments,
        _run_read_record,
    ),
    _Subcommand(
        "check-verdict",
        "check that a report's verdict line is bare and holds an allowed value",
        _add_check_verdict_arguments,
        _run_check_verdict,
    ),
)

TOOL_DESCRIPTION = (
    "Do the bookkeeping of a dependency-security run: read the advisories uv's audit, an "
    "osv-scanner scan or a cargo audit printed, compute lapse dates, read and write the advisory "
    "record and the upkeep register, and check a report's verdict line. The tool computes and "
    "records, and decides nothing."
)


def build_parser(stdout: TextIO, stderr: TextIO) -> argparse.ArgumentParser:
    parser = _Parser(
        prog="security_bookkeeping", description=TOOL_DESCRIPTION, streams=(stdout, stderr)
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True, parser_class=_Parser)
    for subcommand in SUBCOMMANDS:
        sub = subparsers.add_parser(
            subcommand.name, help=subcommand.help, description=subcommand.help,
            streams=(stdout, stderr),
        )
        subcommand.add_arguments(sub)
        sub.set_defaults(handler=subcommand.handler)
    return parser


def run(
    argv: Sequence[str], *, bookkeeping: Bookkeeping, stdout: TextIO, stderr: TextIO
) -> int:
    """Run one subcommand. Standard output is written only after the job has wholly succeeded."""
    parser = build_parser(stdout, stderr)
    try:
        args = parser.parse_args(list(argv))
    except _UsageExit as finished:
        return finished.status
    try:
        outcome = args.handler(bookkeeping, args)
    except BookkeepingRefusal as refusal:
        stderr.write(f"{MESSAGE_PREFIX}{refusal}\n")
        return 1
    if outcome.note:
        stderr.write(outcome.note)
    stdout.write(outcome.stdout)
    return 0


def build_bookkeeping() -> Bookkeeping:
    """The composition root: the one place the real ports are built."""
    return Bookkeeping(
        files=Files(),
        advisories=Advisories(ADVISORY_SERVICE_BASE_URL),
        clock=Clock(),
    )


def main(argv: list[str] | None = None) -> int:
    return run(
        sys.argv[1:] if argv is None else argv,
        bookkeeping=build_bookkeeping(),
        stdout=sys.stdout,
        stderr=sys.stderr,
    )

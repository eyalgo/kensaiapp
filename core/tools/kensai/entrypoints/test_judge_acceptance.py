"""Layer 1 — the judging command: what it writes on each stream, and the status it returns.

`run` is handed a checked mock of `TreeReader` and in-memory streams. Each published line is
written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.entrypoints.judge_acceptance import run
from kensai.ports.tree_reader import TreeReader

CWD = Path("/r/sub")

RECORD = b"""\
who: A Person
when: 2026-12-01
until: 2027-03-01
report: p/security-report.md
line: 08
"""

TAKEN = (
    "{record}: taken — line 8 of p/security-report.md, accepted by A Person on 2026-12-01, "
    "until 2027-03-01\n"
)

NOT_IN_FORM = (
    "r: not a record — not in the record's form. Every line that is not blank and not a # note "
    "is who:, when:, until:, report: or line: with its value, and no key is written twice."
)


class Command:
    """`run` with its reader faked."""

    def __init__(self, content: bytes = RECORD) -> None:
        self.tree_reader = create_autospec(TreeReader, spec_set=True, instance=True)
        self.tree_reader.read_bytes.return_value = content
        self.stdout = io.BytesIO()
        self.stderr = io.StringIO()

    def __call__(self, *argv: str) -> int:
        return run(
            list(argv),
            tree_reader=self.tree_reader,
            cwd=CWD,
            stdout=self.stdout,
            stderr=self.stderr,
        )


def failed(command: Command, *argv: str, status: int = 1) -> list[str]:
    """Run a command that must print nothing on stdout; return its stderr lines."""
    assert command(*argv) == status
    assert command.stdout.getvalue() == b""
    written = command.stderr.getvalue()
    assert written.endswith("\n")
    return written[:-1].split("\n")


def test_a_taken_record_prints_the_one_taken_line_and_exits_0():
    command = Command()

    assert command("some/r") == 0
    assert command.stdout.getvalue() == TAKEN.format(record="some/r").encode()
    assert command.stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("replaced", "by", "key"),
    [
        (b"who: A Person\n", b"", "who"),
        (b"when: 2026-12-01", b"when:    ", "when"),
        (b"until: 2027-03-01", b"until:", "until"),
    ],
    ids=["who-absent", "when-blank", "until-empty"],
)
def test_each_of_who_when_and_until_missing_is_refused_naming_it(replaced, by, key):
    command = Command(RECORD.replace(replaced, by))

    assert failed(command, "r") == [f"r: refused — {key} is missing"]


def test_two_refusals_are_two_lines_in_order():
    command = Command(b"when: 2026-12-01\nreport: p\nline: 1\n")

    assert failed(command, "r") == ["r: refused — who is missing", "r: refused — until is missing"]


@pytest.mark.parametrize(
    ("failure", "line"),
    [
        (
            FileNotFoundError(2, "No such file or directory"),
            "r: not a record — no file is at this path",
        ),
        (
            IsADirectoryError(21, "Is a directory"),
            "r: not a record — this path is a folder, not a file",
        ),
        (
            OSError(62, "Too many levels of\n symbolic links"),
            "r: not judged — this path could not be read: Too many levels of symbolic links",
        ),
        (
            OSError("the disk\nwent away"),
            "r: not judged — this path could not be read: the disk went away",
        ),
    ],
    ids=["nothing", "folder", "system-reason", "no-system-reason"],
)
def test_a_read_that_fails_is_one_line_naming_the_path_and_the_cause(failure, line):
    command = Command()
    command.tree_reader.read_bytes.side_effect = failure

    assert failed(command, "r") == [line]


@pytest.mark.parametrize(
    ("content", "line"),
    [(b"\xff\xfe", "r: not a record — not UTF-8 text"), (b"no colon\n", NOT_IN_FORM)],
    ids=["not-utf8", "not-in-form"],
)
def test_a_file_that_is_no_record_is_one_line_naming_the_path_and_the_cause(content, line):
    assert failed(Command(content), "r") == [line]


@pytest.mark.parametrize(
    ("argv", "cause"),
    [
        (["--check", "r"], "unrecognized arguments: --check"),
        (["r", "s"], "unrecognized arguments: s"),
        (["--hel", "r"], "unrecognized arguments: --hel"),
        ([], "the following arguments are required: record"),
        (["r", "a\nb"], "unrecognized arguments: a b"),
    ],
    ids=["unknown-option", "two-paths", "abbreviated-option", "no-argument", "line-break"],
)
def test_a_command_line_it_cannot_parse_exits_2_with_one_line(argv, cause):
    command = Command()

    assert failed(command, *argv, status=2) == [
        f"judge_acceptance: the command line could not be read, so no record is judged: {cause}. "
        "The help, printed by --help, says how the tool is used."
    ]
    assert command.tree_reader.mock_calls == []


def test_help_exits_0_on_stdout_and_reads_nothing():
    command = Command()

    assert command("--help") == 0

    written = command.stdout.getvalue().decode("utf-8")
    words = " ".join(written.split())
    assert written.startswith("usage: judge_acceptance.py ")
    assert (
        "Judge one acceptance record: a file in which a person accepts one line that a "
        "security-report.md leaves under ## Left for the PM. A record the tool takes prints one "
        "line on standard output, naming the line it accepts, who accepted it, when and until "
        "when, and the tool exits 0. A record it refuses prints one line on standard error for "
        "each thing to fix, and the tool exits 1. A path that holds no record prints one line on "
        "standard error naming the cause, and the tool exits 1. The tool judges the record's own "
        "values only. It does not look for the report or the line the record names, and it "
        "changes no file. Where records live and how one is written is stated in "
        "core/tools/acceptance_records.md."
    ) in words
    assert (
        "record the path of the record file: absolute, or from the folder the tool is run in"
        in words
    )
    assert command.stderr.getvalue() == ""
    assert command.tree_reader.mock_calls == []


@pytest.mark.parametrize(
    ("given", "read"),
    [("a/r", CWD / "a" / "r"), ("/elsewhere/r", Path("/elsewhere/r"))],
    ids=["relative", "absolute"],
)
def test_a_relative_path_is_read_under_cwd_and_an_absolute_one_as_given(given, read):
    command = Command()

    command(given)

    command.tree_reader.read_bytes.assert_called_once_with(read)


def test_a_record_naming_a_report_that_does_not_exist_is_taken():
    command = Command(
        RECORD.replace(b"p/security-report.md", b"nowhere/security-report.md").replace(
            b"line: 08", b"line: 3"
        )
    )

    assert command("r") == 0
    assert b"line 3 of nowhere/security-report.md, " in command.stdout.getvalue()


def test_line_breaks_in_the_path_report_and_who_keep_each_output_one_line():
    content = RECORD.replace(b"p/security-report.md", "p\rq s".encode()).replace(
        b"A Person", "A\r  Person".encode()
    )
    taken = Command(content)
    refused = Command(b"")

    assert taken("a\nb\r\nc ") == 0
    assert taken.stdout.getvalue().decode() == (
        "a b c : taken — line 8 of p q s, accepted by A Person on 2026-12-01, until 2027-03-01\n"
    )
    assert failed(refused, "a\nb")[0] == "a b: refused — who is missing"


def test_a_path_with_a_non_utf8_byte_is_written_back_as_given():
    given = b"r\xff".decode("utf-8", "surrogateescape")
    command = Command()

    assert command(given) == 0
    assert command.stdout.getvalue().startswith(b"r\xff: taken ")


def test_the_read_is_the_only_call_made():
    command = Command()

    command("r")

    assert command.tree_reader.mock_calls == [call.read_bytes(CWD / "r")]

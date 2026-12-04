"""Layer 1 — the register command: what it writes on each stream, and the status it returns.

`run` is handed checked mocks of `Git` and `TreeReader` and in-memory streams. Each refusal line
is written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.acceptance_record import ACCEPTANCE_HOME
from kensai.entrypoints.security_register import run
from kensai.ports.git import Git, GitError, TreeEntry
from kensai.ports.tree_reader import TreeReader

CWD = Path("/r/sub")
TOP = Path("/r")
CATALOGUE = Path("/c/ssdf_catalogue.toml")
COMMIT_ID = "0123456789abcdef0123456789abcdef01234567"

CATALOGUE_BYTES = b"""\
framework = "NIST SP 800-218"
version = "Version 1.1"

[[controls]]
identifier = "PW.7.2"
title = "Review code"

[[controls.evidence]]
check = "gitleaks"
statement = "what gitleaks writes"
ssdf_words = "words"
ssdf_place = "task statement"
"""

REGISTER = (
    "# Security evidence register — NIST SSDF\n\n"
    f"Commit read: `{COMMIT_ID}`\n"
    "Catalogue: NIST SP 800-218, Version 1.1\n"
    "Reports: 1 tracked, 0 could not be read\n\n"
    "## PW.7.2 — Review code\n\n"
    "Evidence: gitleaks — what gitleaks writes\n\n"
    "- `a/security-report.md` — gitleaks\n\n"
    "## Reports that could not be read\n\n"
    "none\n\n"
    "## Left for the PM\n\n"
    "Judged on: 2027-01-01 — the committer date of the commit read, in UTC\n"
    "Lines: 0 left, 0 accepted, 0 lapsed, 0 not accepted\n"
    "Acceptance records: 0 read, 0 not taken\n\n"
    "none\n\n"
    "## Acceptance records not taken\n\n"
    "none\n"
)

NOT_READ = "security_register: the command line could not be read, so no register is printed: "
SEE_HELP = ". The help, printed by --help, says how the tool is used.\n"


class RecordingStream(io.BytesIO):
    """A byte stream that keeps each write it is given apart."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[bytes] = []

    def write(self, data) -> int:
        self.writes.append(bytes(data))
        return super().write(data)


class Command:
    """`run` with its collaborators faked and every one of them answering."""

    def __init__(self) -> None:
        self.git = create_autospec(Git, spec_set=True, instance=True)
        self.git.top_level.return_value = TOP
        self.git.rev_parse.return_value = COMMIT_ID
        self.git.tree_listing.return_value = {"a/security-report.md": TreeEntry("100644", "abc")}
        self.git.blob_bytes.return_value = (
            "## Scanners\n\n- gitleaks: 8.30.1 — found nothing\n".encode()
        )
        self.git.log.return_value = ["1798767000"]
        self.tree_reader = create_autospec(TreeReader, spec_set=True, instance=True)
        self.tree_reader.read_bytes.return_value = CATALOGUE_BYTES
        self.stdout = RecordingStream()
        self.stderr = io.StringIO()

    def __call__(self, *argv: str) -> int:
        return run(
            list(argv),
            git=self.git,
            tree_reader=self.tree_reader,
            cwd=CWD,
            catalogue=CATALOGUE,
            stdout=self.stdout,
            stderr=self.stderr,
        )


def refused(command: Command, *argv: str, status: int = 1) -> str:
    """Run a command that must refuse; return the one line it wrote, without its newline."""
    assert command(*argv) == status
    assert command.stdout.writes == []
    written = command.stderr.getvalue()
    assert written.endswith("\n")
    assert written.splitlines() == [written[:-1]]
    return written[:-1]


def test_success_writes_the_register_bytes_and_nothing_on_stderr():
    command = Command()

    assert command("main") == 0
    assert command.stdout.writes == [REGISTER.encode("utf-8")]
    assert command.stderr.getvalue() == ""
    assert command.git.mock_calls == [
        call.top_level(CWD),
        call.rev_parse(TOP, "main^{commit}"),
        call.tree_listing(TOP, COMMIT_ID),
        call.blob_bytes(TOP, "abc"),
        call.tree_listing(TOP, COMMIT_ID),
        call.log(TOP, f"{COMMIT_ID}^!", format="%ct"),
    ]
    assert command.tree_reader.mock_calls == [call.read_bytes(CATALOGUE)]


def test_the_commit_is_resolved_with_the_commit_suffix():
    command = Command()

    command("v1")

    command.git.rev_parse.assert_called_once_with(TOP, "v1^{commit}")


@pytest.mark.parametrize(
    "failure",
    [GitError(128, "fatal: not a git repository\n"), OSError("git could not be started")],
    ids=["git-fails", "git-cannot-start"],
)
def test_outside_a_repository_exits_1_with_one_line(failure):
    command = Command()
    command.git.top_level.side_effect = failure

    line = refused(command, "main")

    assert line == (
        "security_register: git could not find a work tree holding /r/sub, so no register is "
        "printed. Run the tool from inside the repository whose reports it reads. "
        + " ".join(str(failure).split())
    )
    command.git.rev_parse.assert_not_called()


@pytest.mark.parametrize(
    "failure", [GitError(128, "fatal: Needed a single revision\n"), ValueError("a leading dash")]
)
def test_an_unresolvable_commit_exits_1_naming_it(failure):
    command = Command()
    command.git.rev_parse.side_effect = failure

    line = refused(command, "no-such-ref")

    assert line == (
        'security_register: "no-such-ref" names no commit in the repository at /r, '
        "so no register is printed."
    )
    command.tree_reader.read_bytes.assert_not_called()


def test_a_commit_named_by_its_message_is_resolved_before_the_commit_suffix():
    command = Command()
    command.git.rev_parse.side_effect = ["fedcba", COMMIT_ID]

    assert command(":/fix the parser") == 0
    assert command.git.rev_parse.mock_calls == [
        call(TOP, ":/fix the parser"),
        call(TOP, "fedcba^{commit}"),
    ]
    assert command.git.tree_listing.mock_calls == [call(TOP, COMMIT_ID)] * 2


def test_a_message_that_names_no_commit_exits_1_naming_it_as_given():
    command = Command()
    command.git.rev_parse.side_effect = GitError(128, "fatal: no such message")

    assert refused(command, ":/no such message") == (
        'security_register: ":/no such message" names no commit in the repository at /r, '
        "so no register is printed."
    )
    command.tree_reader.read_bytes.assert_not_called()


@pytest.mark.parametrize("commit", ["", "a  b"])
def test_the_refused_commit_is_quoted_as_it_was_given(commit):
    command = Command()
    command.git.rev_parse.side_effect = GitError(128, "fatal")

    assert refused(command, commit).startswith(f'security_register: "{commit}" names no commit')


def test_a_missing_catalogue_exits_1_naming_the_catalogue():
    command = Command()
    command.tree_reader.read_bytes.side_effect = FileNotFoundError(
        2, "No such file or directory", str(CATALOGUE)
    )

    line = refused(command, "main")

    assert line == (
        "security_register: the catalogue /c/ssdf_catalogue.toml could not be read, "
        "so no register is printed: No such file or directory"
    )
    command.git.tree_listing.assert_not_called()


def test_a_catalogue_failure_with_no_system_reason_still_names_the_cause():
    command = Command()
    command.tree_reader.read_bytes.side_effect = OSError("the disk went away")

    assert refused(command, "main").endswith("so no register is printed: the disk went away")


def test_an_invalid_catalogue_exits_1_naming_the_catalogue_and_cause():
    command = Command()
    command.tree_reader.read_bytes.return_value = b'framework = "NIST SP 800-218"\n'

    line = refused(command, "main")

    assert line == (
        "security_register: the catalogue /c/ssdf_catalogue.toml cannot be used, "
        'so no register is printed. The key "version" is missing from the top level.'
    )
    command.git.tree_listing.assert_not_called()


@pytest.mark.parametrize("operation", ["tree_listing", "blob_bytes"])
@pytest.mark.parametrize(
    "failure",
    [GitError(128, "fatal: bad object\n\n  and a second line\n"), OSError("git\nvanished")],
    ids=["git-fails", "git-cannot-start"],
)
def test_git_failing_while_reading_exits_1_with_gits_message_on_one_line(operation, failure):
    command = Command()
    getattr(command.git, operation).side_effect = failure

    line = refused(command, "main")

    assert line == (
        f"security_register: git could not read the reports of commit {COMMIT_ID}, "
        "so no register is printed. " + " ".join(str(failure).split())
    )


FAILURES = pytest.mark.parametrize(
    "failure",
    [GitError(128, "fatal: bad object\n\n  and a second line\n"), OSError("git\nvanished")],
    ids=["git-fails", "git-cannot-start"],
)


def holding_a_record(command: Command) -> None:
    """Add one record to the commit, its blob under an id of its own."""
    command.git.tree_listing.return_value = {
        "a/security-report.md": TreeEntry("100644", "abc"),
        f"{ACCEPTANCE_HOME}/r": TreeEntry("100644", "def"),
    }


@FAILURES
@pytest.mark.parametrize("operation", ["record-listing", "record-blob"])
def test_git_failing_on_a_record_exits_1_with_one_line(operation, failure):
    command = Command()
    holding_a_record(command)
    if operation == "record-listing":
        listing = command.git.tree_listing.return_value
        command.git.tree_listing.side_effect = [listing, failure]
    else:
        report = command.git.blob_bytes.return_value
        command.git.blob_bytes.side_effect = [report, failure]

    assert refused(command, "main") == (
        f"security_register: git could not read the acceptance records of commit {COMMIT_ID}, "
        "so no register is printed. " + " ".join(str(failure).split())
    )


@FAILURES
def test_git_failing_on_the_date_exits_1_with_one_line(failure):
    command = Command()
    command.git.log.side_effect = failure

    assert refused(command, "main") == (
        f"security_register: git could not read the committer date of commit {COMMIT_ID}, "
        "so no register is printed. " + " ".join(str(failure).split())
    )


def test_a_refused_record_does_not_refuse_the_run():
    command = Command()
    holding_a_record(command)
    report = command.git.blob_bytes.return_value
    command.git.blob_bytes.side_effect = [report, b"who: A Person\n"]

    assert command("main") == 0
    assert (
        f"- `{ACCEPTANCE_HOME}/r` — when is missing; until is missing; report is missing; "
        "line is missing\n"
    ).encode() in command.stdout.getvalue()
    assert command.stderr.getvalue() == ""


@pytest.mark.parametrize(
    ("argv", "cause"),
    [
        (["--since", "main"], "unrecognized arguments: --since"),
        (["main", "other"], "unrecognized arguments: other"),
        (["--hel", "main"], "unrecognized arguments: --hel"),
        ([], "the following arguments are required: commit"),
    ],
    ids=["unknown-option", "second-argument", "abbreviated-option", "no-commit"],
)
def test_an_unknown_option_and_a_missing_commit_exit_2_with_one_line(argv, cause):
    command = Command()

    line = refused(command, *argv, status=2)

    assert f"{line}\n" == f"{NOT_READ}{cause}{SEE_HELP}"
    assert command.git.mock_calls == []
    assert command.tree_reader.mock_calls == []


@pytest.mark.parametrize(
    ("argv", "status"),
    [(["main", "a\nb"], 2), (["no\nsuch\r\nref"], 1)],
    ids=["parser", "commit"],
)
def test_a_refusal_stays_one_line_when_the_argument_holds_a_line_break(argv, status):
    command = Command()
    command.git.rev_parse.side_effect = GitError(128, "fatal")

    line = refused(command, *argv, status=status)

    assert ("a b" if status == 2 else '"no such ref"') in line


def test_help_exits_0_on_stdout_and_reads_nothing():
    command = Command()

    assert command("--help") == 0

    written = command.stdout.getvalue().decode("utf-8")
    words = " ".join(written.split())
    assert written.startswith("usage: security_register.py ")
    assert (
        "Print one commit's security evidence register: every security-report.md the commit "
        "holds, listed under each NIST SSDF control that one of its checks is evidence of. After "
        "those lists, the register lists every line the reports leave under ## Left for the PM "
        "as accepted, lapsed or not accepted. That state comes from the acceptance records the "
        "commit holds, judged on the commit's own committer date in UTC, and "
        "core/tools/acceptance_records.md says how a record is written. The reports and the "
        "records are read from the commit, never from the working tree, and the tool changes "
        "nothing in the repository. The catalogue of controls is read as this checkout holds "
        "it. Run the tool from inside the repository it reads."
    ) in words
    assert (
        "commit the commit to read: a full or short hash, a branch name, or any other name git "
        "resolves to a commit"
    ) in words
    assert command.stderr.getvalue() == ""
    assert command.git.mock_calls == []
    assert command.tree_reader.mock_calls == []

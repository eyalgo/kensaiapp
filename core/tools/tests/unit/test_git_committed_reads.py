"""Tests of the two reads of committed objects on the `Git` port, through the checked `ProcessRunner`.

`committed_changes` and `committed_diff` name the folder to git with `-C`, and start the child in
the process's own folder. The cases that run real git are in
`../integration/test_adapters_git_committed_reads.py`.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.ports.git import Git, GitError
from kensai.ports.process_runner import CompletedBytes, ProcessRunner

PROGRAM = Path("/opt/x/git")
BUILT_ENV = {"HOME": "/h"}
REPO = "/work/repo"


def adapter_over(stdout: bytes = b"", *, exit_code: int = 0, stderr: str = ""):
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run_bytes.return_value = CompletedBytes(exit_code, stdout, stderr)
    return CommandLineGit(runner=runner, program=PROGRAM, env=dict(BUILT_ENV)), runner


def the_one_bytes_call(runner):
    runner.run_bytes.assert_called_once()
    runner.run.assert_not_called()
    return runner.run_bytes.call_args


def committed_changes(adapter, base="main", revision="feature"):
    return adapter.committed_changes(Path(REPO), base, revision)


def committed_diff(adapter, base="main", revision="feature", paths=("a/CHANGELOG.md",)):
    return adapter.committed_diff(Path(REPO), base, revision, paths=list(paths))


BOTH = pytest.mark.parametrize("read", [committed_changes, committed_diff], ids=["changes", "diff"])


def test_each_new_operation_raises_not_implemented_on_a_bare_port():
    with pytest.raises(NotImplementedError):
        Git().committed_changes(Path(REPO), "main", "feature")
    with pytest.raises(NotImplementedError):
        Git().committed_diff(Path(REPO), "main", "feature", paths=["a"])


def test_committed_changes_asks_for_the_changes_since_the_base_with_the_folder_named_by_dash_c():
    adapter, runner = adapter_over()

    committed_changes(adapter)

    call = the_one_bytes_call(runner)
    assert call.args == (
        [str(PROGRAM), "--literal-pathspecs", "-C", REPO, "diff", "--name-status",
         "--find-renames", "-z", "main...feature", "--"],
    )
    assert call.kwargs == {"cwd": Path(), "env": BUILT_ENV, "input": ""}


def test_committed_changes_answers_the_records_with_renames_paired():
    adapter, _ = adapter_over(b"M\0a.md\0R100\0old.md\0new.md\0A\0c.md\0")

    assert committed_changes(adapter) == [
        ("M", "a.md", None), ("R100", "old.md", "new.md"), ("A", "c.md", None),
    ]


def test_committed_changes_returns_none_when_the_listing_ends_inside_a_record():
    adapter, _ = adapter_over(b"R100\0old.md")

    assert committed_changes(adapter) is None


def test_committed_changes_keeps_a_carriage_return_and_a_byte_that_is_not_utf8_in_a_path():
    adapter, _ = adapter_over(b"A\0dir\r/x\0A\0bad\xff/y\0")

    assert committed_changes(adapter) == [
        ("A", "dir\r/x", None), ("A", b"bad\xff/y".decode("utf-8", "surrogateescape"), None),
    ]


def test_committed_diff_asks_for_the_paths_literally_with_no_context_colour_or_external_diff():
    adapter, runner = adapter_over()

    committed_diff(adapter, paths=("a/CHANGELOG.md", "b/CHANGELOG.md"))

    call = the_one_bytes_call(runner)
    assert call.args == (
        [str(PROGRAM), "--literal-pathspecs", "-C", REPO, "diff", "--find-renames", "-U0",
         "--no-color", "--no-ext-diff", "main...feature", "--", "a/CHANGELOG.md",
         "b/CHANGELOG.md"],
    )
    assert call.kwargs == {"cwd": Path(), "env": BUILT_ENV, "input": ""}


def test_committed_diff_reads_a_byte_that_is_not_utf8_as_the_replacement_character():
    adapter, _ = adapter_over(b"+bad \xff line\n")

    assert committed_diff(adapter) == "+bad \ufffd line\n"


def test_committed_diff_keeps_every_carriage_return():
    adapter, _ = adapter_over(b"+one\r\n+two \r three\n")

    assert committed_diff(adapter) == "+one\r\n+two \r three\n"


@BOTH
def test_a_committed_read_raises_git_error_when_git_ends_with_an_error(read):
    adapter, _ = adapter_over(exit_code=128, stderr="fatal: bad revision\n")

    with pytest.raises(GitError) as raised:
        read(adapter)

    assert (raised.value.exit_code, raised.value.stderr) == (128, "fatal: bad revision\n")


@BOTH
def test_a_committed_read_refuses_a_base_starting_with_a_dash_before_running_git(read):
    adapter, runner = adapter_over()

    with pytest.raises(ValueError):
        read(adapter, base="-x")

    assert runner.mock_calls == []


@BOTH
def test_a_committed_read_does_not_refuse_a_revision_starting_with_a_dash(read):
    adapter, runner = adapter_over()

    read(adapter, revision="-x")

    assert "main...-x" in the_one_bytes_call(runner).args[0]


@BOTH
def test_a_committed_read_lets_the_runners_os_error_through(read):
    adapter, runner = adapter_over()
    failure = FileNotFoundError("no such program")
    runner.run_bytes.side_effect = failure

    with pytest.raises(FileNotFoundError) as raised:
        read(adapter)

    assert raised.value is failure

"""Tests of `Git.changes_against`: the port's signature, git's call and the listing it prints.

The adapter is driven through the checked mock of `ProcessRunner`. The cases over the real git are
in `../integration/test_adapters_git.py`.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.ports.git import FileChange, Git, GitError
from kensai.ports.process_runner import CompletedBytes, ProcessRunner

REPO = Path("/r")
PROGRAM = Path("/opt/x/git")
FIRST, SECOND, PARENT = "a" * 40, "b" * 40, "c" * 40
BLOBS = "100644 100644 1111111 2222222"


def adapter_over(*fields: str, exit_code: int = 0):
    """The adapter over a runner that prints `fields`, each ended by a NUL byte."""
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    printed = "".join(f"{field}\0" for field in fields).encode("utf-8", "surrogateescape")
    runner.run_bytes.return_value = CompletedBytes(exit_code, printed, "refused")
    return CommandLineGit(runner=runner, program=PROGRAM, env={}), runner


def test_the_port_operation_raises_not_implemented():
    with pytest.raises(NotImplementedError):
        Git().changes_against(REPO, {FIRST: PARENT})


def test_every_commit_is_asked_of_one_git_run():
    adapter, runner = adapter_over(FIRST, SECOND)

    adapter.changes_against(REPO, {FIRST: PARENT, SECOND: FIRST})

    argv = [str(PROGRAM), "diff-tree", "--stdin", "--always", "-r", "-z", "-M", "--raw", "--numstat"]
    assert runner.mock_calls == [
        call.run_bytes(argv, cwd=REPO, env={}, input=f"{FIRST} {PARENT}\n{SECOND} {FIRST}\n")
    ]


def test_no_commit_starts_no_git():
    adapter, runner = adapter_over()

    assert adapter.changes_against(REPO, {}) == {}
    assert runner.mock_calls == []


def test_each_commits_files_carry_their_lines_and_whether_they_are_new():
    adapter, _ = adapter_over(
        FIRST,
        f":{BLOBS} M", "edited.py", f":{BLOBS} A", "made.py", f":{BLOBS} D", "gone.py",
        "3\t1\tedited.py", "20\t0\tmade.py", "0\t7\tgone.py",
        SECOND,
        f":{BLOBS} M", "other.py",
        "1\t1\tother.py",
    )

    assert adapter.changes_against(REPO, {FIRST: PARENT, SECOND: PARENT}) == {
        FIRST: [
            FileChange("edited.py", is_new=False, added=3, removed=1),
            FileChange("made.py", is_new=True, added=20, removed=0),
            FileChange("gone.py", is_new=False, added=0, removed=7),
        ],
        SECOND: [FileChange("other.py", is_new=False, added=1, removed=1)],
    }


def test_a_renamed_file_is_one_change_at_its_new_path_and_is_not_new():
    adapter, _ = adapter_over(
        FIRST, f":{BLOBS} R086", "old.py", "new.py", "4\t2\t", "old.py", "new.py"
    )

    assert adapter.changes_against(REPO, {FIRST: PARENT}) == {
        FIRST: [FileChange("new.py", is_new=False, added=4, removed=2)]
    }


def test_a_binary_file_counts_no_lines():
    adapter, _ = adapter_over(FIRST, f":{BLOBS} A", "model.bin", "-\t-\tmodel.bin")

    assert adapter.changes_against(REPO, {FIRST: PARENT}) == {
        FIRST: [FileChange("model.bin", is_new=True, added=0, removed=0)]
    }


def test_a_commit_that_changed_nothing_has_no_files():
    adapter, _ = adapter_over(FIRST)

    assert adapter.changes_against(REPO, {FIRST: PARENT}) == {FIRST: []}


def test_a_path_is_kept_whatever_its_bytes_and_whatever_it_looks_like():
    odd = ["見本\tone.md", ":colon.md", "\udcff.md", SECOND]
    raw = [field for path in odd for field in (f":{BLOBS} M", path)]
    adapter, _ = adapter_over(FIRST, *raw, *(f"1\t0\t{path}" for path in odd))

    (changes,) = adapter.changes_against(REPO, {FIRST: PARENT}).values()

    assert [change.path for change in changes] == odd


def test_a_failed_run_raises_git_error():
    adapter, _ = adapter_over(exit_code=128)

    with pytest.raises(GitError):
        adapter.changes_against(REPO, {FIRST: PARENT})

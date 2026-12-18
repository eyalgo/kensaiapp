"""Tests of `GitBranchObserver`, over the checked mock of the `Git` port."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.commit_builder.branch_observer import GitBranchObserver, _added_line_numbers
from kensai.ports.git import Git, GitError

REPO = "/work/repo"


def observer_over():
    git = create_autospec(Git, spec_set=True, instance=True)
    return GitBranchObserver(git), git


def test_changes_asks_the_port_for_the_committed_changes_since_the_base():
    observer, git = observer_over()
    git.committed_changes.return_value = [("M", "a/CHANGELOG.md", None)]

    assert observer.changes(REPO, "main", "feature") == [("M", "a/CHANGELOG.md", None)]

    assert git.mock_calls == [call.committed_changes(Path(REPO), "main", "feature")]


@pytest.mark.parametrize(
    "answer",
    [GitError(128, "fatal: bad revision"), ValueError("starts with a dash"), None],
    ids=["git-error", "value-error", "listing-cut-short"],
)
def test_changes_answers_none_when_the_port_raises_git_error_or_value_error_or_answers_none(answer):
    observer, git = observer_over()
    if answer is None:
        git.committed_changes.return_value = None
    else:
        git.committed_changes.side_effect = answer

    assert observer.changes(REPO, "main", "feature") is None


def test_changes_lets_a_missing_git_program_through():
    observer, git = observer_over()
    git.committed_changes.side_effect = FileNotFoundError("no git")

    with pytest.raises(FileNotFoundError):
        observer.changes(REPO, "main", "feature")


DIFF = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -0,0 +1,2 @@\n+one\n+two\n"


@pytest.mark.parametrize(
    ("new_path", "paths"),
    [(None, ["old/CHANGELOG.md"]), ("new/CHANGELOG.md", ["old/CHANGELOG.md", "new/CHANGELOG.md"])],
    ids=["no-rename", "rename"],
)
def test_added_line_numbers_asks_the_port_for_the_diff_of_the_one_path_or_both_paths_of_a_rename(
    new_path, paths
):
    observer, git = observer_over()
    git.committed_diff.return_value = DIFF

    result = observer.added_line_numbers(REPO, "main", "feature", "old/CHANGELOG.md", new_path)

    assert result == [1, 2]
    assert git.mock_calls == [call.committed_diff(Path(REPO), "main", "feature", paths=paths)]


@pytest.mark.parametrize("failure", [GitError(1, "x"), ValueError("dash")], ids=["git", "value"])
def test_added_line_numbers_answers_none_for_git_error_and_value_error_and_lets_os_error_through(
    failure,
):
    observer, git = observer_over()
    git.committed_diff.side_effect = failure
    assert observer.added_line_numbers(REPO, "main", "feature", "a", None) is None

    git.committed_diff.side_effect = FileNotFoundError("no git")
    with pytest.raises(FileNotFoundError):
        observer.added_line_numbers(REPO, "main", "feature", "a", None)


@pytest.mark.parametrize("where", ["id", "bytes"])
@pytest.mark.parametrize("failure", [GitError(128, "x"), ValueError("dash")], ids=["git", "value"])
def test_branch_file_lines_answers_none_when_git_cannot_give_the_blob(where, failure):
    observer, git = observer_over()
    git.rev_parse.return_value = "abc"
    (git.rev_parse if where == "id" else git.blob_bytes).side_effect = failure

    assert observer.branch_file_lines(REPO, "feature", "a/CHANGELOG.md") is None


def test_branch_file_lines_asks_for_the_blob_at_the_branch_and_path():
    observer, git = observer_over()
    git.rev_parse.return_value = "abc"
    git.blob_bytes.return_value = b"x\n"

    assert observer.branch_file_lines(REPO, "feature", "a/CHANGELOG.md") == ["x", ""]

    assert git.mock_calls == [
        call.rev_parse(Path(REPO), "feature:a/CHANGELOG.md"),
        call.blob_bytes(Path(REPO), "abc"),
    ]


def test_branch_file_lines_splits_on_newline_alone_and_keeps_every_other_separator():
    observer, git = observer_over()
    git.rev_parse.return_value = "abc"
    lines = ["one\r", "two \r three", "v\x0b", "f\x0c", "n\u0085", "l\u2028"]
    git.blob_bytes.return_value = "\n".join(lines).encode("utf-8")

    assert observer.branch_file_lines(REPO, "feature", "CHANGELOG.md") == lines


def test_branch_file_lines_decodes_a_byte_that_is_not_utf8_as_the_replacement_character():
    observer, git = observer_over()
    git.rev_parse.return_value = "abc"
    git.blob_bytes.return_value = b"bad \xff line\nnext"

    assert observer.branch_file_lines(REPO, "feature", "CHANGELOG.md") == ["bad \ufffd line", "next"]


def test_added_line_numbers_function_reads_only_lines_the_diff_marks_added():
    diff = "\n".join([
        "diff --git a/CHANGELOG.md b/CHANGELOG.md",
        "--- a/CHANGELOG.md",
        "+++ b/CHANGELOG.md",
        "@@ -3,5 +3,6 @@",
        " context",
        "+added one",
        "",
        "+added two",
        "-removed",
        " context again",
    ])

    assert _added_line_numbers(diff) == [4, 6]


def test_added_line_numbers_function_counts_no_header_of_a_second_file():
    diff = "\n".join([
        "diff --git a/old b/old",
        "--- a/old",
        "+++ /dev/null",
        "@@ -1 +0,0 @@",
        "-gone",
        "\\ No newline at end of file",
        "diff --git a/new b/new",
        "--- /dev/null",
        "+++ b/new",
        "@@ -0,0 +1,2 @@",
        "+one",
        "+two",
    ])

    assert _added_line_numbers(diff) == [1, 2]


def test_added_line_numbers_function_splits_on_newline_alone():
    added = ["+one\r", "+two \r three", "+v\x0bv", "+f\x0cf", "+n\u0085n", "+l\u2028l", "+last"]
    diff = "\n".join(["diff --git a/x b/x", "@@ -0,0 +1,7 @@", *added, ""])

    assert _added_line_numbers(diff) == [1, 2, 3, 4, 5, 6, 7]


def test_the_observer_is_a_plain_class_a_subclass_may_forward_through():
    git = create_autospec(Git, spec_set=True, instance=True)
    git.committed_changes.return_value = [("A", "x", None)]
    seen = []

    class Recording(GitBranchObserver):
        def branch_file_lines(self, repo, branch, path):
            seen.append(path)
            return super().branch_file_lines(repo, branch, path)

    observer = Recording(git)
    git.rev_parse.return_value = "abc"
    git.blob_bytes.return_value = b"x"

    assert observer.changes(REPO, "main", "feature") == [("A", "x", None)]
    assert observer.branch_file_lines(REPO, "feature", "p") == ["x"]
    assert seen == ["p"]

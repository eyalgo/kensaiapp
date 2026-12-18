"""Layer-1 tests of the reads the merge and advance operations make about refs.

Each is handed a checked mock of the `Git` port that raises where git gives no answer, and each
answers "no answer" rather than raising. No git starts and no folder is touched.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.ref_reads import (
    current_branch,
    is_ancestor,
    merge_head_line,
    merge_in_progress,
    rev,
    short_sha,
)
from kensai.ports.git import Git, GitError

REPO = "/r"
FAILURES = [GitError(128, "fatal: nothing"), ValueError("starts with a dash")]


def git_raising(failure: BaseException) -> Git:
    """The checked `Git` whose every read raises `failure`."""
    git = create_autospec(Git, spec_set=True, instance=True)
    for read in (
        git.rev_parse, git.current_branch, git.is_ancestor, git.short_id, git.one_line_log
    ):
        read.side_effect = failure
    return git


@pytest.mark.parametrize("failure", FAILURES, ids=type)
def test_short_sha_answers_empty_when_git_raises(failure):
    assert short_sha(REPO, "feature", git=git_raising(failure)) == ""


@pytest.mark.parametrize("failure", FAILURES, ids=type)
def test_is_ancestor_answers_false_when_git_raises(failure):
    assert is_ancestor(REPO, "main", "feature", git=git_raising(failure)) is False


def test_rev_and_current_branch_answer_none_when_git_gives_no_answer():
    git = git_raising(GitError(128, "fatal: not a git repository"))

    assert rev(REPO, "MERGE_HEAD", git=git) is None
    assert current_branch(REPO, git=git) is None


def test_merge_in_progress_is_false_when_merge_head_does_not_resolve():
    assert merge_in_progress(REPO, git=git_raising(GitError(128, "fatal: bad revision"))) is False


@pytest.mark.parametrize("failure", FAILURES, ids=type)
def test_merge_head_line_falls_back_to_the_full_id_when_git_raises(failure):
    assert merge_head_line(REPO, "f" * 40, git=git_raising(failure)) == "f" * 40


@pytest.mark.parametrize(
    "read",
    [
        lambda git: is_ancestor(REPO, "main", "feature", git=git),
        lambda git: short_sha(REPO, "feature", git=git),
        lambda git: merge_head_line(REPO, "f" * 40, git=git),
    ],
    ids=["is_ancestor", "short_sha", "merge_head_line"],
)
def test_a_missing_git_program_still_raises_in_the_reads_that_catch_two_errors(read):
    with pytest.raises(FileNotFoundError):
        read(git_raising(FileNotFoundError("git")))

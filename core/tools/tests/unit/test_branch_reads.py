"""Layer-1 tests of `branch_reads`: what a branch is measured against, over a checked `Git`."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.branch_reads import (
    LANDING_BASE,
    branch_changes,
    checked_out_branch,
    merge_base,
)
from kensai.ports.git import Git, GitError

REPO = "/some/repo"


def _git() -> Git:
    return create_autospec(Git, spec_set=True, instance=True)


def test_the_landing_base_is_main():
    assert LANDING_BASE == "main"


def test_merge_base_returns_where_the_branch_left_the_base():
    git = _git()
    git.merge_base.return_value = "abc123"

    assert merge_base(REPO, "main", git=git) == "abc123"
    git.merge_base.assert_called_once_with(Path(REPO), "main", "HEAD")


@pytest.mark.parametrize("answer", [None, "", "\n"])
def test_merge_base_is_none_when_the_two_share_no_history(answer):
    git = _git()
    git.merge_base.return_value = answer

    assert merge_base(REPO, "main", git=git) is None


@pytest.mark.parametrize(
    "error", [GitError(128, "no such ref"), ValueError("-x"), FileNotFoundError(REPO)]
)
def test_merge_base_is_none_when_git_cannot_answer_or_the_base_starts_with_a_dash(error):
    git = _git()
    git.merge_base.side_effect = error

    assert merge_base(REPO, "-x", git=git) is None


def test_branch_changes_lists_the_records_git_answers():
    git = _git()
    records = [("M", "a.py", None), ("R100", "old.py", "new.py")]
    git.changed_files.return_value = records

    assert branch_changes(REPO, "abc123", git=git) == records
    git.changed_files.assert_called_once_with(Path(REPO), "abc123")


@pytest.mark.parametrize("error", [GitError(128, "failed"), FileNotFoundError(REPO)])
def test_a_comparison_git_fails_lists_no_change(error):
    git = _git()
    git.changed_files.side_effect = error

    assert branch_changes(REPO, "abc123", git=git) == []


def test_a_listing_that_ends_inside_a_record_lists_no_change():
    git = _git()
    git.changed_files.return_value = None

    assert branch_changes(REPO, "abc123", git=git) == []


def test_a_unicode_decode_error_is_not_swallowed_by_the_change_listing():
    git = _git()
    git.changed_files.side_effect = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    with pytest.raises(UnicodeDecodeError):
        branch_changes(REPO, "abc123", git=git)


def test_checked_out_branch_names_the_branch():
    git = _git()
    git.current_branch.return_value = "feature"

    assert checked_out_branch(REPO, git=git) == "feature"
    git.current_branch.assert_called_once_with(Path(REPO))


@pytest.mark.parametrize(
    "outcome", [None, GitError(128, "not a repository"), NotADirectoryError(REPO)]
)
def test_checked_out_branch_is_none_for_a_detached_head_or_when_git_cannot_answer(outcome):
    git = _git()
    if isinstance(outcome, BaseException):
        git.current_branch.side_effect = outcome
    else:
        git.current_branch.return_value = outcome

    assert checked_out_branch(REPO, git=git) is None

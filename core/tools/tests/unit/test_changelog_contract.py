"""Tests of the changelog contract, over the checked mock of `GitBranchObserver`."""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.branch_observer import GitBranchObserver
from kensai.domain.commit_builder.changelog_contract import (
    _branch_adds_changelog_entry,
    changelog_refusal,
    _missing_changelog_entry_refusal,
    _unreleased_line_numbers,
    user_invisible_refusal,
)

REPO = "/work/repo"
WITH_ENTRY = ["# Changelog", "## [Unreleased]", "- an entry"]


def observer_over(changes, *, added=None, lines=None):
    """A checked observer whose changes are `changes`; `added` and `lines` answer by path."""
    observer = create_autospec(GitBranchObserver, spec_set=True, instance=True)
    observer.changes.return_value = changes
    observer.added_line_numbers.side_effect = lambda repo, base, branch, old, new: (added or {})[
        new or old
    ]
    observer.branch_file_lines.side_effect = lambda repo, branch, path: (lines or {})[path]
    return observer


def refusal(observer, reason=None, target="main"):
    return changelog_refusal(REPO, "feature", target, reason, observer)


def test_a_declared_reason_asks_the_observer_nothing():
    observer = observer_over([])

    assert refusal(observer, reason="a tooling change") is None

    assert observer.mock_calls == []


def test_a_target_other_than_main_asks_the_observer_nothing():
    observer = observer_over([])

    assert refusal(observer, target="other") is None

    assert observer.mock_calls == []


def test_main_with_no_reason_and_no_entry_is_refused_with_the_missing_entry_text():
    observer = observer_over([("M", "CHANGELOG.md", None)], added={"CHANGELOG.md": []})

    assert refusal(observer) == _missing_changelog_entry_refusal("feature")
    assert "the branch adds no entry under ## [Unreleased] in any CHANGELOG.md" in refusal(observer)


def test_main_with_no_reason_and_an_entry_is_not_refused():
    observer = observer_over(
        [("M", "CHANGELOG.md", None)], added={"CHANGELOG.md": [3]}, lines={"CHANGELOG.md": WITH_ENTRY}
    )

    assert refusal(observer) is None


def test_an_observer_that_cannot_list_the_changes_refuses_nothing():
    observer = observer_over(None)

    assert refusal(observer) is None
    assert _branch_adds_changelog_entry(REPO, "feature", observer) is None


@pytest.mark.parametrize("withheld", ["added-lines", "text"])
@pytest.mark.parametrize("second_has_entry", [True, False], ids=["second-has-entry", "second-has-none"])
def test_a_changelog_whose_added_lines_or_text_git_cannot_give_counts_for_nothing(
    withheld, second_has_entry
):
    first, second = "a/CHANGELOG.md", "b/CHANGELOG.md"
    observer = observer_over(
        [("M", first, None), ("M", second, None)],
        added={first: None if withheld == "added-lines" else [3], second: [3] if second_has_entry else []},
        lines={first: None if withheld == "text" else WITH_ENTRY, second: WITH_ENTRY},
    )

    assert (refusal(observer) is None) is second_has_entry


def test_only_a_file_named_exactly_changelog_md_is_read():
    observer = observer_over([("M", "docs/NOT_CHANGELOG.md", None), ("A", "CHANGELOG.md.bak", None)])

    assert refusal(observer) == _missing_changelog_entry_refusal("feature")

    observer.added_line_numbers.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [("R100", "a/CHANGELOG.md", "b/CHANGELOG.md"), ("D", "CHANGELOG.md", None)],
    ids=["pure-move", "removal"],
)
def test_a_pure_move_and_a_removal_add_nothing(change):
    destination = change[2] or change[1]
    observer = observer_over([change], added={destination: []})

    assert refusal(observer) == _missing_changelog_entry_refusal("feature")


def test_only_an_added_line_that_is_not_blank_or_a_heading_under_unreleased_counts():
    lines = ["# Changelog", "## [Unreleased]   ", "- a", "", "### x", "## [1.0]", "- old"]

    assert _unreleased_line_numbers(lines) == {3, 4, 5}
    for added, expected in (([4], False), ([5], False), ([7], False), ([3], True)):
        observer = observer_over(
            [("M", "CHANGELOG.md", None)], added={"CHANGELOG.md": added}, lines={"CHANGELOG.md": lines}
        )
        assert _branch_adds_changelog_entry(REPO, "feature", observer) is expected, added


@pytest.mark.parametrize("target", ["main", "other"])
def test_a_blank_reason_is_refused_whatever_the_target_and_names_the_target(target):
    assert user_invisible_refusal("feature", target, "  ") == "\n".join([
        f"commit_builder: refusing to merge feature into {target} — --user-invisible was "
        "given a blank reason.",
        "  Give a one-line reason that says why the merge changes nothing a user sees.",
    ])


@pytest.mark.parametrize("reason", ["a\nb", "a\rb"], ids=["line-feed", "carriage-return"])
def test_a_reason_holding_a_line_feed_or_a_carriage_return_is_refused(reason):
    assert user_invisible_refusal("feature", "other", reason) == "\n".join([
        "commit_builder: refusing to merge feature into other — the --user-invisible "
        "reason contains a line break.",
        "  Give the reason on one line.",
    ])


@pytest.mark.parametrize(
    "reason",
    ["a\x0bb", "a\x0cb", "a\u0085b", "a\u2028b", "  padded  ", None],
    ids=["vt", "ff", "nel", "ls", "padded", "none"],
)
def test_a_reason_is_judged_as_given_never_trimmed(reason):
    assert user_invisible_refusal("feature", "main", reason) is None

"""Layer-1 tests of `copy_declaration`: the copy sources a branch declares, over checked ports."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.copy_declaration import (
    _copy_declaration_refusal,
    _copy_source_key,
    _copy_unresolvable_refusal,
    declared_copy_sources,
    record_copy_sources,
    resolve_copy_declaration,
)
from kensai.ports.git import Git, GitError
from kensai.ports.referent_tree import ReferentTree

REPO = "/the/repo"
SHA = "c0ffee" * 6 + "abcd"


def _git(*, branch: str | None = "feature") -> Git:
    git = create_autospec(Git, spec_set=True, instance=True)
    git.current_branch.return_value = branch
    git.git_path.return_value = Path("/src/.git/HEAD")
    git.rev_parse.return_value = SHA
    git.config_values.return_value = []
    return git


def _tree(source: str = "/abs/src") -> ReferentTree:
    tree = create_autospec(ReferentTree, spec_set=True, instance=True)
    tree.resolved.return_value = Path(source)
    return tree


def test_the_source_key_is_the_per_branch_kensaiapp_copy_source_key():
    assert _copy_source_key("feature") == "branch.feature.kensaiappCopySource"


def test_declared_sources_read_back_as_repo_and_sha_pairs():
    git = _git()
    git.config_values.return_value = [f"{SHA} /one", f"{'d' * 40} /two"]

    assert declared_copy_sources(REPO, "feature", git=git) == [("/one", SHA), ("/two", "d" * 40)]
    git.config_values.assert_called_once_with(Path(REPO), "branch.feature.kensaiappCopySource")


def test_a_stored_path_holding_a_space_reads_back_whole():
    git = _git()
    git.config_values.return_value = [f"{SHA} /a path/with space"]

    assert declared_copy_sources(REPO, "feature", git=git) == [("/a path/with space", SHA)]


@pytest.mark.parametrize(
    ("branch", "stored", "error"),
    [
        (None, None, None),
        ("feature", [], None),
        ("feature", None, GitError(128, "bad config")),
        ("feature", None, FileNotFoundError(REPO)),
    ],
)
def test_no_branch_or_nothing_stored_declares_no_sources(branch, stored, error):
    git = _git()
    git.config_values.return_value = stored
    git.config_values.side_effect = error

    assert declared_copy_sources(REPO, branch, git=git) == []


def test_a_source_already_recorded_is_not_recorded_twice():
    git = _git()
    git.config_values.return_value = [f"{SHA} /src"]

    record_copy_sources(REPO, "feature", [("/src", SHA)], git=git)

    git.add_config_value.assert_not_called()


def test_the_same_source_twice_in_one_call_is_recorded_once():
    git = _git()

    record_copy_sources(REPO, "feature", [("/src", SHA), ("/src", SHA)], git=git)

    git.add_config_value.assert_called_once_with(
        Path(REPO), "branch.feature.kensaiappCopySource", f"{SHA} /src"
    )


def test_a_new_source_is_recorded_as_sha_then_absolute_path():
    git = _git()

    record_copy_sources(REPO, "feature", [("/src", SHA)], git=git)

    git.add_config_value.assert_called_once_with(
        Path(REPO), "branch.feature.kensaiappCopySource", f"{SHA} /src"
    )


def test_a_record_git_refuses_lets_the_git_error_through():
    git = _git()
    git.add_config_value.side_effect = GitError(255, "could not lock config file")

    with pytest.raises(GitError, match="could not lock config file"):
        record_copy_sources(REPO, "feature", [("/src", SHA)], git=git)


def test_a_declaration_on_a_detached_head_is_refused_with_the_builders_text():
    resolved, refusal = resolve_copy_declaration(
        REPO, [["/src", "HEAD"]], git=_git(branch=None), files=_tree()
    )

    assert resolved == []
    assert refusal == "\n".join(
        [
            "commit_builder: refusing to commit — --copied-from needs a branch, "
            "and HEAD is detached.",
            "A declaration is recorded against the checked-out branch, so with no branch "
            "it would apply to no commit.",
            "Nothing was staged and nothing was recorded.",
            "Ways out: check out the branch that will carry the copy, then run the command "
            "again.",
        ]
    )


def test_a_declaration_on_main_is_refused_with_the_builders_text():
    resolved, refusal = resolve_copy_declaration(
        REPO, [["/src", "HEAD"]], git=_git(branch="main"), files=_tree()
    )

    assert resolved == []
    assert refusal == "\n".join(
        [
            "commit_builder: refusing to commit — --copied-from is declared on main.",
            "The marker guard does not run on main, so a declaration there would change "
            "nothing.",
            "Nothing was staged and nothing was recorded.",
            "Ways out: drop --copied-from, because commits on main are not checked against it, "
            "or make the copy on a feature branch and declare the source there.",
        ]
    )


@pytest.mark.parametrize("error", [GitError(128, "not a git repository"), NotADirectoryError("f")])
def test_a_source_that_is_in_no_repository_or_not_there_or_a_file_is_refused_as_not_a_repository(
    error,
):
    git = _git()
    git.git_path.side_effect = error

    resolved, refusal = resolve_copy_declaration(
        REPO, [["../src", "HEAD"]], git=git, files=_tree()
    )

    assert resolved == []
    assert refusal == _copy_unresolvable_refusal(
        "../src",
        "HEAD",
        "'../src' is not a git repository.",
        "check the path, or give the path of the repository the file was copied from.",
    )
    git.git_path.assert_called_once_with(Path("/abs/src"), "HEAD")


@pytest.mark.parametrize("revision", ["no-such-name", "", "-x", "HEAD^{tree}"])
def test_a_revision_that_names_no_commit_is_refused_by_name(revision):
    git = _git()
    git.rev_parse.side_effect = GitError(128, "unknown revision")

    resolved, refusal = resolve_copy_declaration(
        REPO, [["../src", revision]], git=git, files=_tree()
    )

    assert resolved == []
    assert refusal == _copy_unresolvable_refusal(
        "../src",
        revision,
        f"'{revision}' names no commit in '../src'.",
        "check the revision is spelled correctly and exists in that repository.",
    )


def test_the_first_source_that_cannot_be_declared_refuses_and_returns_none_resolved():
    git = _git()
    git.rev_parse.side_effect = [SHA, GitError(128, "unknown revision")]
    tree = create_autospec(ReferentTree, spec_set=True, instance=True)
    tree.resolved.side_effect = [Path("/abs/one"), Path("/abs/two")]

    resolved, refusal = resolve_copy_declaration(
        REPO, [["one", "HEAD"], ["two", "nope"]], git=git, files=tree
    )

    assert resolved == []
    assert refusal is not None and "--copied-from 'two' 'nope' does not resolve." in refusal
    git.add_config_value.assert_not_called()


def test_a_relative_source_is_resolved_to_an_absolute_path_through_the_referent_tree():
    git = _git()
    tree = _tree("/abs/src")

    resolved, refusal = resolve_copy_declaration(REPO, [["../src", "HEAD"]], git=git, files=tree)

    assert refusal is None
    assert resolved == [("/abs/src", SHA)]
    tree.resolved.assert_called_once_with(Path("../src"))
    git.rev_parse.assert_called_once_with(Path("/abs/src"), "HEAD^{commit}")


def test_the_refusal_texts_read_as_they_did_in_the_builder():
    assert _copy_declaration_refusal(["why one", "why two"], "do this") == (
        "why one\nwhy two\nNothing was staged and nothing was recorded.\nWays out: do this"
    )
    assert _copy_unresolvable_refusal("r", "v", "the reason", "the way out") == (
        "commit_builder: refusing to commit — --copied-from 'r' 'v' does not resolve.\n"
        "the reason\n"
        "Nothing was staged and nothing was recorded.\n"
        "Ways out: the way out"
    )

"""Tests of `commit_builder.py`: where git gives it no answer, the result stays what it was.

Each case drives `commit_builder.main` on real git under `tmp_path` and pins what the command
prints, on which stream, and the exit status it returns. A read that fails on git's side is
answered as "nothing", "no" or a refusal, and never as an uncaught exception.
"""

from __future__ import annotations

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _advance_argv,
    _advance_repo,
    _init_repo,
)

NOT_A_REPOSITORY = "fatal: not a git repository (or any of the parent directories): .git"
DETACHED_HEAD_REFUSAL = (
    "commit_builder: refusing to advance — HEAD is detached.\n"
    "Ways out: check out the branch that should take the advance.\n"
)


def _merge_of_nosuch_argv(repo, target_branch: str, bump: list[str]) -> list[str]:
    return [
        "--repo", str(repo),
        "merge",
        "--branch", "nosuch",
        "--target-branch", target_branch,
        "--description", "bring in nothing",
        "--branch-commits", "nosuch: add nothing",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        *bump,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ]


def test_commit_in_a_folder_that_is_not_a_repository_relays_gits_refusal(tmp_path, capfd):
    folder = tmp_path / "notrepo"
    folder.mkdir()
    (folder / "a.txt").write_text("a\n")

    exit_code = commit_builder.main([
        "--repo", str(folder),
        "commit",
        "--subject", "product: change nothing",
        "--actor", "developer",
        "--directional", "Michi: none — exercise the no-answer cases",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
        "--add", "a.txt",
    ])

    captured = capfd.readouterr()
    assert exit_code == 128
    assert NOT_A_REPOSITORY in captured.err
    assert captured.out == ""


@pytest.mark.parametrize("bump", [[], ["--bump"]], ids=["plain", "bare-bump"])
def test_merge_of_a_branch_that_does_not_resolve_prints_gits_refusal_and_no_hint(
    tmp_path, capfd, bump
):
    main_branch = _init_repo(tmp_path)

    exit_code = commit_builder.main(_merge_of_nosuch_argv(tmp_path, main_branch, bump))

    captured = capfd.readouterr()
    assert exit_code == 1
    assert "merge: nosuch - not something we can merge" in captured.err
    assert captured.out == ""
    assert "resume" not in captured.err.lower()
    assert not (tmp_path / ".git" / "MERGE_HEAD").exists()


def test_advance_in_a_folder_that_is_not_a_repository_gives_the_detached_head_refusal(
    tmp_path, capfd
):
    folder = tmp_path / "notrepo"
    folder.mkdir()

    exit_code = commit_builder.main(_advance_argv(folder, "main"))

    captured = capfd.readouterr()
    assert exit_code == 1
    assert captured.err == DETACHED_HEAD_REFUSAL
    assert captured.out == ""


def test_advance_on_a_detached_head_gives_the_same_refusal(tmp_path, capfd):
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", "--detach", "HEAD")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    assert exit_code == 1
    assert captured.err == DETACHED_HEAD_REFUSAL
    assert captured.out == ""


def test_advance_on_a_branch_with_no_commit_relays_gits_refusal(tmp_path, capfd):
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", "--orphan", "unborn")
    git("rm", "-rf", "-q", ".")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    assert exit_code == 128
    assert (
        "fatal: Non-fast-forward commit does not make sense into an empty head" in captured.err
    )
    assert "resume" not in captured.err.lower()
    assert not (tmp_path / ".git" / "MERGE_HEAD").exists()


def test_advance_with_nothing_to_take_writes_its_line_to_stdout_and_nothing_to_stderr(
    tmp_path, capfd
):
    main_branch, git = _advance_repo(tmp_path)
    short = git("rev-parse", "--short", main_branch).stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    assert exit_code == 0
    assert (
        captured.out
        == f"commit_builder: feature already holds {main_branch} ({short}) — nothing to take\n"
    )
    assert captured.err == ""

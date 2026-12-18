"""Layer 5 — a commit answers for its own files, held by the real git hooks.

Each case runs git in a scratch repository hooked to this checkout's `core/githooks`, with the
scratch-repository helpers of `test_githooks.py`. `work` is a branch whose earlier commit, made
past the hooks, grew a file that was already over its budget on `main`.
"""

from __future__ import annotations

from pathlib import Path

from test_githooks import (
    BIG,
    MERGE_MESSAGE,
    _assert_committed,
    _assert_refused_for_size,
    _big_repo,
    _commit_all,
    _git,
    _numbered,
    _run,
    _size_line,
    _tip,
    _write,
)
from test_moved_tests_at_the_hooks import TESTS_LEFT_LINE, _repo_before_the_split, _split

GROWN = _size_line(BIG, 500, 600)


def _branch_that_grew_the_big_file(tmp_path: Path) -> tuple[Path, Path]:
    """`main` holds a 500-line source; `work`, checked out, has committed it at 600."""
    repo, stub_dir = _big_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _write(repo, BIG, _numbered(600))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo, stub_dir


def _assert_merge_refused_for_the_growth(repo, stub_dir, before, result):
    assert result.returncode != 0
    assert _tip(repo, stub_dir, "HEAD") == before
    assert GROWN in result.stderr.splitlines()


def test_a_commit_changing_another_file_lands_beside_a_big_file_an_earlier_commit_grew(tmp_path):
    repo, stub_dir = _branch_that_grew_the_big_file(tmp_path)
    _write(repo, "other.py", _numbered(3, "OTHER"))

    _assert_committed(repo, stub_dir)


def test_a_commit_changing_the_grown_big_file_without_shrinking_it_is_refused(tmp_path):
    repo, stub_dir = _branch_that_grew_the_big_file(tmp_path)
    _write(repo, BIG, _numbered(599))

    _assert_refused_for_size(repo, stub_dir, _size_line(BIG, 500, 599))


def test_a_one_step_merge_into_main_is_refused_for_growth_the_commits_passed(tmp_path):
    repo, stub_dir = _branch_that_grew_the_big_file(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "main")
    before = _tip(repo, stub_dir, "HEAD")

    result = _git(repo, stub_dir, "merge", "--no-ff", "-m", MERGE_MESSAGE, "work")

    _assert_merge_refused_for_the_growth(repo, stub_dir, before, result)


def test_the_commit_concluding_a_two_step_merge_into_main_is_refused_for_it_too(tmp_path):
    repo, stub_dir = _branch_that_grew_the_big_file(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "main")
    before = _tip(repo, stub_dir, "HEAD")
    _run(repo, stub_dir, "merge", "--no-ff", "--no-commit", "work")

    result = _git(repo, stub_dir, "commit", "-m", MERGE_MESSAGE)

    _assert_merge_refused_for_the_growth(repo, stub_dir, before, result)


def test_taking_mains_advance_lands_when_main_changed_only_other_files(tmp_path):
    repo, stub_dir = _branch_that_grew_the_big_file(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "main")
    _write(repo, "other.py", _numbered(3, "OTHER"))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    _run(repo, stub_dir, "checkout", "-q", "work")
    before = _tip(repo, stub_dir, "HEAD")

    result = _git(repo, stub_dir, "merge", "--no-ff", "-m", MERGE_MESSAGE, "main")

    assert result.returncode == 0, result.stderr
    assert _tip(repo, stub_dir, "HEAD") != before


def _branch_that_moved_a_piece_and_left_its_tests(tmp_path: Path) -> tuple[Path, Path]:
    """`work`, checked out, has committed a split past the hooks that left its test behind."""
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _split(repo)
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo, stub_dir


def test_a_commit_changing_another_file_lands_beside_an_earlier_move_that_left_its_tests(
    tmp_path,
):
    repo, stub_dir = _branch_that_moved_a_piece_and_left_its_tests(tmp_path)
    _write(repo, "other.py", _numbered(3, "OTHER"))

    _assert_committed(repo, stub_dir)


def test_a_one_step_merge_into_main_is_refused_for_an_earlier_move_that_left_its_tests(
    tmp_path,
):
    repo, stub_dir = _branch_that_moved_a_piece_and_left_its_tests(tmp_path)
    _write(repo, "other.py", _numbered(3, "OTHER"))
    _assert_committed(repo, stub_dir)
    _run(repo, stub_dir, "checkout", "-q", "main")
    before = _tip(repo, stub_dir, "HEAD")

    result = _git(repo, stub_dir, "merge", "--no-ff", "-m", MERGE_MESSAGE, "work")

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "HEAD") == before
    assert TESTS_LEFT_LINE in result.stderr.splitlines()

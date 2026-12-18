"""Layer 5 — the moved-tests check, run by the real git hooks.

Each case runs git in a scratch repository on `main`, hooked to this checkout's `core/githooks`,
with the scratch-repository helpers of `test_githooks.py`.
"""

from __future__ import annotations

from pathlib import Path

from test_githooks import (
    _assert_committed,
    _assert_refused_for_size,
    _assert_the_merge_is_refused,
    _commit_all,
    _numbered,
    _run,
    _scratch_repo,
    _tip,
    _write,
)

OLD = "src/big.py"
NEW = "src/small.py"
OLD_TEST = "tests/test_big.py"
NEW_TEST = "tests/test_small.py"

MOVED_PIECE = "def moved():\n    return 1\n"
KEPT_PIECE = "def stays():\n    return 2\n"
MOVED_CASE = "def test_moved():\n    assert moved() == 1\n"
KEPT_CASE = "def test_stays():\n    assert stays() == 2\n"

TESTS_LEFT_LINE = (
    f"{OLD}: this commit moves moved out of this file into {NEW}. {OLD_TEST} still names moved "
    "in test_moved. Those tests move, every assertion unchanged, into a test file named "
    "test_small.py or test_src_small.py, which this commit neither creates nor changes."
)


def _repo_before_the_split(tmp_path: Path) -> tuple[Path, Path]:
    """A hooked repository whose `main` holds two functions and one test file for both."""
    repo, stub_dir = _scratch_repo(tmp_path)
    _run(repo, stub_dir, "symbolic-ref", "HEAD", "refs/heads/main")
    _write(repo, OLD, MOVED_PIECE + KEPT_PIECE)
    _write(repo, OLD_TEST, MOVED_CASE + KEPT_CASE)
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo, stub_dir


def _split(repo: Path) -> None:
    """One function moved out into a new file, its test left where it was."""
    _write(repo, OLD, KEPT_PIECE)
    _write(repo, NEW, MOVED_PIECE)


def test_a_split_leaving_its_tests_behind_is_refused_at_pre_commit(tmp_path):
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _split(repo)

    _assert_refused_for_size(repo, stub_dir, TESTS_LEFT_LINE)


def test_the_same_split_with_its_tests_moved_lands(tmp_path):
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _split(repo)
    _write(repo, OLD_TEST, KEPT_CASE)
    _write(repo, NEW_TEST, MOVED_CASE)

    _assert_committed(repo, stub_dir)


def test_a_one_step_merge_landing_a_split_that_left_its_tests_is_refused_and_left_in_progress(
    tmp_path,
):
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _split(repo)
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0

    _assert_the_merge_is_refused(repo, stub_dir, TESTS_LEFT_LINE)


def test_one_commit_hears_the_moved_tests_check_beside_the_size_guard(tmp_path):
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _split(repo)
    _write(repo, "src/long.py", _numbered(401))
    before = _tip(repo, stub_dir, "HEAD")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "HEAD") == before
    assert TESTS_LEFT_LINE in result.stderr.splitlines()
    assert (
        "src/long.py: this file has 0 counted lines at the base and 401 in this commit, so this "
        "commit takes it over its budget of 400."
    ) in result.stderr.splitlines()

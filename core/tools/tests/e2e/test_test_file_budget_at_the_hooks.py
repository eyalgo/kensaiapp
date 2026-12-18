"""Layer 5 — a test file's budget, held by the size guard through the real git hooks.

Each case runs git in a scratch repository on `main`, hooked to this checkout's `core/githooks`,
with the scratch-repository helpers of `test_githooks.py`.
"""

from __future__ import annotations

from pathlib import Path

from test_githooks import (
    _assert_committed,
    _assert_refused_for_size,
    _commit_all,
    _numbered,
    _run,
    _scratch_repo,
    _write,
)

BIG_TEST = "tests/test_big.py"


def _repo_with_a_big_test_file(tmp_path: Path) -> tuple[Path, Path]:
    """A hooked repository whose one commit, on `main`, holds an 850-line test file."""
    repo, stub_dir = _scratch_repo(tmp_path)
    _run(repo, stub_dir, "symbolic-ref", "HEAD", "refs/heads/main")
    _write(repo, BIG_TEST, _numbered(850))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo, stub_dir


def test_a_commit_growing_a_test_file_over_800_is_refused_naming_it_and_both_sizes(tmp_path):
    repo, stub_dir = _repo_with_a_big_test_file(tmp_path)
    _write(repo, BIG_TEST, _numbered(851))

    _assert_refused_for_size(
        repo,
        stub_dir,
        f"{BIG_TEST}: this test file has 850 counted lines at the base and 851 in this commit, "
        "over its budget of 800, and this commit does not shrink it.",
    )


def test_a_commit_shrinking_a_big_test_file_lands(tmp_path):
    repo, stub_dir = _repo_with_a_big_test_file(tmp_path)
    _write(repo, BIG_TEST, _numbered(849))

    _assert_committed(repo, stub_dir)


def test_a_commit_creating_a_test_file_over_800_is_refused(tmp_path):
    repo, stub_dir = _repo_with_a_big_test_file(tmp_path)
    _write(repo, "tests/test_new.py", _numbered(801, "NEW"))

    _assert_refused_for_size(
        repo,
        stub_dir,
        "tests/test_new.py: this test file has 0 counted lines at the base and 801 in this "
        "commit, so this commit takes it over its budget of 800.",
    )

"""Layer 5 — the branch check `build_chain` hands the chain runs both commit checks.

A refusal from either check is the same repair (CP-2707), so the check the chain is handed gives
the size guard's lines and then the moved-tests check's, and a branch neither can read reaches the
chain as a `GitError` (CP-2693). Git runs for real in a scratch repository made with the helpers
of `test_githooks.py` and `test_moved_tests_at_the_hooks.py`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import chain_development as cd
from kensai.ports.git import GitError
from test_githooks import _commit_all, _numbered, _run, _write
from test_moved_tests_at_the_hooks import NEW, OLD, OLD_TEST, _repo_before_the_split, _split

# Sorted after the moved piece's old file, so a check joined by path alone would put it second.
GROWN = "src/zz.py"
GROWN_LINE = (
    f"{GROWN}: this file has 500 counted lines at the base and 600 at the branch's tip, over its "
    "budget of 400, and the branch does not shrink it."
)


def _branch_check(tmp_path: Path):
    return cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                          engine_path="/e").branch_check


def _repo_with_work(tmp_path: Path, *, grow: bool, split: bool) -> Path:
    """`main` holds the moved-tests repository and a 500-line source; `work` commits on it."""
    repo, stub_dir = _repo_before_the_split(tmp_path)
    _write(repo, GROWN, _numbered(500))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _write(repo, GROWN, _numbered(600 if grow else 499))
    if split:
        _split(repo)
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo


def test_the_size_lines_come_before_the_moved_tests_lines(tmp_path):
    repo = _repo_with_work(tmp_path, grow=True, split=True)

    lines = _branch_check(tmp_path)(str(repo), "work")

    assert len(lines) == 2
    assert lines[0] == GROWN_LINE
    assert lines[1].startswith(f"{OLD}: this branch moves moved out of this file into {NEW}. ")
    assert f"{OLD_TEST} still names moved in test_moved." in lines[1]


def test_a_branch_both_checks_pass_gives_no_line(tmp_path):
    repo = _repo_with_work(tmp_path, grow=False, split=False)

    assert _branch_check(tmp_path)(str(repo), "work") == []


def test_a_branch_the_checks_cannot_read_raises_a_git_error(tmp_path):
    repo = _repo_with_work(tmp_path, grow=False, split=False)

    with pytest.raises(GitError):
        _branch_check(tmp_path)(str(repo), "no-such-branch")

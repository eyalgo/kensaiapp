"""Layer 5 — the size guard judges the commit git is making, run as git runs the `pre-commit` shim.

WHY THIS FILE EXISTS: these tests sat in `test_githooks.py`, a file over its test file budget,
which the rename of the commit builder had to touch. The section moved here with every assertion
unchanged. The scratch-repository helpers the rest of the shims' suite shares stay in
`test_githooks.py`, and this file imports them from there.
"""

from __future__ import annotations

import pytest

from test_githooks import (
    BIG,
    TRAILERS,
    _assert_committed,
    _assert_refused_for_size,
    _big_repo,
    _commit_a_note_on_work,
    _commit_all,
    _git,
    _numbered,
    _run,
    _size_line,
    _tip,
    _write,
)



@pytest.mark.parametrize(
    "selection", [("-a",), ("--", BIG)], ids=["commit-all", "commit-named-paths"]
)
def test_a_commit_git_stages_for_itself_is_judged_on_what_it_commits(tmp_path, selection):
    """CP-2639: every commit `git commit` makes. With `-a` or named paths git commits a temporary
    index and leaves the file unstaged in the real one, so a guard that read the real index would
    see the big file unchanged and let it grow."""
    repo, stub_dir = _big_repo(tmp_path)
    _write(repo, BIG, _numbered(501))
    before = _tip(repo, stub_dir, "HEAD")

    result = _git(repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}", *selection)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "HEAD") == before
    assert _size_line(BIG, 500, 501) in result.stderr.splitlines()


def test_a_commit_in_a_linked_worktree_is_measured_against_main(tmp_path):
    """CP-2637 and CP-2639 where a walk commits: a branch in a linked worktree, whose index and
    `HEAD` live under the main repository's git folder."""
    repo, stub_dir = _big_repo(tmp_path)
    linked = tmp_path / "linked"
    _run(repo, stub_dir, "worktree", "add", "-q", "-b", "work", str(linked))
    _write(linked, BIG, _numbered(490))
    _assert_committed(linked, stub_dir)
    _write(linked, BIG, _numbered(499) + "BACK = 1\n")

    _assert_refused_for_size(linked, stub_dir, _size_line(BIG, 500, 500))


def test_the_commit_concluding_a_two_step_merge_of_mains_advance_lands(tmp_path):
    """CP-2637 at `pre-commit`: while a two-step merge is concluded, the base is the merge base of
    `main` and the merge being made, `MERGE_HEAD` included, so a big file only `main` grew is not
    the branch's to shrink."""
    repo, stub_dir = _big_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _commit_a_note_on_work(repo, stub_dir)
    _run(repo, stub_dir, "checkout", "-q", "main")
    _write(repo, BIG, _numbered(510))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    _run(repo, stub_dir, "checkout", "-q", "work")
    staged = _git(repo, stub_dir, "merge", "--no-ff", "--no-commit", "main")
    assert staged.returncode == 0, staged.stdout + staged.stderr

    message = "take main by hand\n\nMerge-Authorized: Developer\nSurface: Claude Code"

    result = _git(repo, stub_dir, "commit", "-m", message)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir)

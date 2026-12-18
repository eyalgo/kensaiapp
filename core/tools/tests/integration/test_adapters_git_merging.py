"""Layer-2 tests of the five operations the commit builder asks of the git port, on the real git.

Each case builds a repository under `tmp_path` and drives `CommandLineGit` through the real
`SubprocessRunner`. The adapter's argv, read through the checked mock of `ProcessRunner`, is
`../unit/test_git_merging.py`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports.git import GitError

GIT = shutil.which("git")
IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}

pytestmark = pytest.mark.skipif(GIT is None, reason="needs the real git")


def git(repo: Path, *arguments: str) -> str:
    done = subprocess.run(
        [GIT, "-C", str(repo), *arguments],
        capture_output=True, text=True, check=True, env={**os.environ, **IDENTITY},
    )
    return done.stdout


def adapter() -> CommandLineGit:
    return CommandLineGit(
        runner=SubprocessRunner(), program=Path(GIT), env={**os.environ, **IDENTITY}
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    (folder / "a.txt").write_text("one\n")
    git(folder, "add", "a.txt")
    git(folder, "commit", "--quiet", "-m", "first")
    return folder


def branch_with_file(repo: Path, branch: str, name: str, text: str) -> None:
    git(repo, "checkout", "--quiet", "-b", branch)
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "--quiet", "-m", f"{branch} commit")
    git(repo, "checkout", "--quiet", "main")


def test_a_one_step_merge_lands_and_runs_the_hooks(repo):
    branch_with_file(repo, "feature", "b.txt", "two\n")
    hook = repo / ".git" / "hooks" / "commit-msg"
    hook.write_text(f"#!/bin/sh\necho ran > '{repo / 'hook-ran'}'\n")
    hook.chmod(0o755)

    completed = adapter().merge(repo, "feature", message="merge feature", verbatim=False)

    assert completed.exit_code == 0
    assert (repo / "hook-ran").read_text() == "ran\n"
    assert git(repo, "log", "-1", "--format=%s%n%P").splitlines()[0] == "merge feature"


def test_a_no_commit_merge_conflict_leaves_merge_head(repo):
    branch_with_file(repo, "feature", "a.txt", "theirs\n")
    (repo / "a.txt").write_text("ours\n")
    git(repo, "commit", "--quiet", "-am", "ours")

    completed = adapter().merge(repo, "feature", message=None, verbatim=False)

    assert completed.exit_code != 0
    assert (repo / ".git" / "MERGE_HEAD").exists()


def test_commit_staged_verbatim_keeps_a_trailing_space_that_the_default_strips(repo):
    (repo / "b.txt").write_text("b\n")
    git(repo, "add", "b.txt")
    adapter().commit_staged(repo, "kept \n", verbatim=True)
    (repo / "c.txt").write_text("c\n")
    git(repo, "add", "c.txt")
    adapter().commit_staged(repo, "stripped \n", verbatim=False)

    assert git(repo, "log", "-2", "--format=%B", "--no-show-signature").startswith("stripped\n")
    assert git(repo, "show", "-s", "--format=%B", "HEAD~1").startswith("kept \n")


def test_is_ancestor_is_true_false_and_git_error_on_an_unborn_branch(repo, tmp_path):
    branch_with_file(repo, "feature", "b.txt", "two\n")
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    git(unborn, "init", "--quiet", "--initial-branch=main")

    assert adapter().is_ancestor(repo, "main", "feature") is True
    assert adapter().is_ancestor(repo, "feature", "main") is False
    with pytest.raises(GitError):
        adapter().is_ancestor(unborn, "main", "main")


def test_short_id_and_one_line_log_read_a_commit(repo):
    full = git(repo, "rev-parse", "HEAD").strip()

    short = adapter().short_id(repo, "HEAD")
    line = adapter().one_line_log(repo, "HEAD")

    assert full.startswith(short) and 7 <= len(short) < len(full)
    assert line == f"{short} first"


def test_a_repo_folder_that_is_not_there_gives_git_error_never_os_error(tmp_path):
    missing = tmp_path / "not-there"

    for read in (
        lambda: adapter().is_ancestor(missing, "a", "b"),
        lambda: adapter().short_id(missing, "a"),
        lambda: adapter().one_line_log(missing, "a"),
    ):
        with pytest.raises(GitError):
            read()
    assert adapter().merge(missing, "a", message="m", verbatim=False).exit_code == 128
    assert adapter().commit_staged(missing, "m", verbatim=False).exit_code == 128

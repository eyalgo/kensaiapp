"""Layer-2 tests of `committed_changes` and `committed_diff`, on real git.

Each runs the machine's git over a repository the test makes under `tmp_path`. A path some disks
refuse is committed with git's own object commands, which need no working tree.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports.git import GitError

from test_adapters_git import new_repository, real_git
from test_adapters_git_branch_reads import git_in

GIT = shutil.which("git")
ENTRY = b"## [Unreleased]\n- an entry\n"


def plumbing(repo: Path, *arguments: bytes | str, index: Path, input: bytes = b"") -> bytes:
    """One git object command over a private index, so the repository's own is never touched."""
    env = {"HOME": str(repo.parent), "GIT_CONFIG_NOSYSTEM": "1", "GIT_INDEX_FILE": str(index),
           "PATH": "/usr/bin:/bin"}
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    return subprocess.run([GIT, "-C", str(repo), *identity, *arguments], input=input,
                          capture_output=True, check=True, env=env).stdout


def commit_paths(repo: Path, branch: str, paths: dict[bytes, bytes], parent: str) -> None:
    """Commit `paths` onto `parent`'s tree as `branch`, with no work tree and no checkout."""
    index = repo.parent / "scratch-index"
    index.unlink(missing_ok=True)
    plumbing(repo, "read-tree", parent, index=index)
    for path, content in paths.items():
        blob = plumbing(repo, "hash-object", "-w", "--stdin", index=index, input=content).strip()
        cacheinfo = b"100644," + blob + b"," + path
        plumbing(repo, "update-index", "--add", b"--cacheinfo", cacheinfo, index=index)
    tree = plumbing(repo, "write-tree", index=index).strip()
    commit = plumbing(repo, "commit-tree", tree, "-p", parent, "-m", "x", index=index).strip()
    plumbing(repo, "update-ref", f"refs/heads/{branch}", commit, index=index)


def repository_on_main(tmp_path: Path) -> Path:
    repo = new_repository(tmp_path / "repo")
    git_in(repo, "branch", "-M", "main")
    return repo


def decoded(path: bytes) -> str:
    return path.decode("utf-8", errors="surrogateescape")


def test_committed_changes_on_real_git_pairs_a_rename_and_sees_only_the_branchs_own_commits(tmp_path):
    repo = repository_on_main(tmp_path)
    body = "".join(f"line {number}\n" for number in range(40))
    (repo / "old.txt").write_text(body, encoding="utf-8")
    git_in(repo, "add", "old.txt")
    git_in(repo, "commit", "-q", "-m", "add")
    git_in(repo, "checkout", "-q", "-b", "feature")
    git_in(repo, "mv", "old.txt", "new.txt")
    (repo / "new.txt").write_text(body + "one more\n", encoding="utf-8")
    git_in(repo, "commit", "-q", "-am", "rename")
    git_in(repo, "checkout", "-q", "main")
    (repo / "landed.txt").write_text("landed\n", encoding="utf-8")
    git_in(repo, "add", "landed.txt")
    git_in(repo, "commit", "-q", "-m", "landed on main")

    records = real_git(tmp_path).committed_changes(repo, "main", "feature")

    assert records is not None
    assert [(status[0], old, new) for status, old, new in records] == [("R", "old.txt", "new.txt")]


def test_committed_reads_on_real_git_ignore_the_index_and_the_working_tree(tmp_path):
    repo = repository_on_main(tmp_path)
    for name in ("staged.txt", "loose.txt"):
        (repo / name).write_text("one\n", encoding="utf-8")
    git_in(repo, "add", ".")
    git_in(repo, "commit", "-q", "-m", "add")
    git_in(repo, "checkout", "-q", "-b", "feature")
    (repo / "staged.txt").write_text("two\n", encoding="utf-8")
    git_in(repo, "add", "staged.txt")
    (repo / "loose.txt").write_text("two\n", encoding="utf-8")
    git = real_git(tmp_path)

    assert git.committed_changes(repo, "main", "feature") == []
    assert git.committed_diff(repo, "main", "feature", paths=["staged.txt", "loose.txt"]) == ""


def test_committed_reads_on_real_git_take_a_path_literally(tmp_path):
    repo = repository_on_main(tmp_path)
    folders = [b"[ab]", b"a", b"a*", b"ab", b"q?", b"qx", b":top"]
    commit_paths(repo, "base", {folder + b"/CHANGELOG.md": b"one\n" for folder in folders}, "main")
    commit_paths(repo, "feature", {folder + b"/CHANGELOG.md": b"two\n" for folder in folders}, "base")
    git = real_git(tmp_path)

    for folder in folders:
        path = decoded(folder) + "/CHANGELOG.md"
        text = git.committed_diff(repo, "base", "feature", paths=[path])
        assert text.count("diff --git") == 1, folder
        assert f"b/{path}" in text.splitlines()[0], folder

    records = git.committed_changes(repo, "base", "feature")
    assert records is not None and len(records) == len(folders)


def test_committed_reads_on_real_git_keep_a_path_that_is_not_utf8_or_holds_a_carriage_return(tmp_path):
    repo = repository_on_main(tmp_path)
    odd = [b"dir\r/CHANGELOG.md", b"bad\xff/CHANGELOG.md"]
    commit_paths(repo, "feature", {path: ENTRY for path in odd}, "main")
    git = real_git(tmp_path)

    records = git.committed_changes(repo, "main", "feature")

    assert records is not None
    assert sorted(old for _, old, _ in records) == sorted(decoded(path) for path in odd)
    for path in odd:
        assert "+- an entry" in git.committed_diff(repo, "main", "feature", paths=[decoded(path)])


def test_committed_diff_on_real_git_ignores_colour_and_external_diff_settings(tmp_path):
    repo = repository_on_main(tmp_path)
    commit_paths(repo, "feature", {b"CHANGELOG.md": ENTRY}, "main")
    plain = git_in(repo, "diff", "--find-renames", "-U0", "--no-color", "--no-ext-diff",
                   "main...feature", "--", "CHANGELOG.md")
    for key, value in (("color.ui", "always"), ("color.diff", "always"), ("diff.external", "false")):
        git_in(repo, "config", key, value)
    env = {"HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1", "GIT_EXTERNAL_DIFF": "false"}
    git = CommandLineGit(runner=SubprocessRunner(), program=Path(GIT), env=env)

    text = git.committed_diff(repo, "main", "feature", paths=["CHANGELOG.md"])

    assert text == plain
    assert "\x1b" not in text


def _unresolved(tmp_path):
    return repository_on_main(tmp_path), "main", "nowhere"


def _no_merge_base(tmp_path):
    repo = repository_on_main(tmp_path)
    git_in(repo, "checkout", "-q", "--orphan", "other")
    git_in(repo, "commit", "-q", "--allow-empty", "-m", "unrelated")
    return repo, "main", "other"


def _folder_not_there(tmp_path):
    return tmp_path / "nowhere", "main", "feature"


def _folder_is_a_file(tmp_path):
    (tmp_path / "file").write_text("x", encoding="utf-8")
    return tmp_path / "file", "main", "feature"


def _no_repository(tmp_path):
    (tmp_path / "plain").mkdir()
    return tmp_path / "plain", "main", "feature"


@pytest.mark.parametrize("read", ["committed_changes", "committed_diff"])
@pytest.mark.parametrize(
    "case",
    [_unresolved, _no_merge_base, _folder_not_there, _folder_is_a_file, _no_repository],
    ids=["unresolved", "no-merge-base", "not-there", "a-file", "no-repository"],
)
def test_committed_reads_on_real_git_raise_git_error_for_a_revision_that_does_not_resolve_no_merge_base_and_a_folder_git_cannot_use(
    tmp_path, case, read
):
    repo, base, revision = case(tmp_path)
    arguments = {"paths": ["CHANGELOG.md"]} if read == "committed_diff" else {}

    with pytest.raises(GitError):
        getattr(real_git(tmp_path), read)(repo, base, revision, **arguments)

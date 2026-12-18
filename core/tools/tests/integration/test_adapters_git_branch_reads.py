"""Layer-2 tests of the five operations the branch marker guard asks of the git port, on real git.

Each runs the machine's git over a repository the test makes under `tmp_path`.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.ports.git import GitError

from test_adapters_git import new_repository, real_git

GIT = shutil.which("git")


def git_in(repo: Path, *arguments: str) -> str:
    completed = subprocess.run(
        [GIT, "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *arguments],
        capture_output=True, text=True, check=True,
        env={"HOME": str(repo.parent), "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin"},
    )
    return completed.stdout


def test_current_branch_on_real_git_names_the_branch_and_gives_none_when_detached(tmp_path):
    repo = new_repository(tmp_path / "repo")
    git_in(repo, "checkout", "-q", "-b", "feature/x")
    git = real_git(tmp_path)

    assert git.current_branch(repo) == "feature/x"

    git_in(repo, "checkout", "-q", "--detach")
    assert git.current_branch(repo) is None


def test_changed_files_on_real_git_pairs_a_rename(tmp_path):
    repo = new_repository(tmp_path / "repo")
    body = "".join(f"line {number}\n" for number in range(40))
    (repo / "old.txt").write_text(body, encoding="utf-8")
    git_in(repo, "add", "old.txt")
    git_in(repo, "commit", "-q", "-m", "add")
    git_in(repo, "mv", "old.txt", "new.txt")
    (repo / "new.txt").write_text(body + "one more\n", encoding="utf-8")

    records = real_git(tmp_path).changed_files(repo, "HEAD")

    assert records is not None
    assert [(status[0], old, new) for status, old, new in records] == [("R", "old.txt", "new.txt")]


def test_config_values_on_real_git_return_an_empty_list_for_an_unset_key(tmp_path):
    repo = new_repository(tmp_path / "repo")

    assert real_git(tmp_path).config_values(repo, "branch.nothing.kensaiappCopySource") == []


def test_config_values_on_real_git_read_what_add_config_value_stored_in_order(tmp_path):
    repo = new_repository(tmp_path / "repo")
    git = real_git(tmp_path)

    git.add_config_value(repo, "branch.x.key", "aaa /a path/with space")
    git.add_config_value(repo, "branch.x.key", "bbb /b")

    assert git.config_values(repo, "branch.x.key") == ["aaa /a path/with space", "bbb /b"]


def test_add_config_value_on_real_git_raises_git_error_with_gits_reason_when_the_config_file_is_locked(
    tmp_path,
):
    repo = new_repository(tmp_path / "repo")
    (repo / ".git" / "config.lock").write_text("", encoding="utf-8")

    with pytest.raises(GitError) as raised:
        real_git(tmp_path).add_config_value(repo, "branch.x.key", "v")

    assert "could not lock config file" in str(raised.value)


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_blob_id_equals_git_hash_object_no_filters_in_a_sha1_and_a_sha256_repository(
    tmp_path, object_format
):
    repo = tmp_path / "repo"
    repo.mkdir()
    git_in(repo, "init", "-q", f"--object-format={object_format}")
    content = b"one\r\ntwo\n\xff\x00tail"
    hashed = subprocess.run(
        [GIT, "-C", str(repo), "hash-object", "--no-filters", "--stdin"],
        input=content, capture_output=True, check=True,
    ).stdout.decode().strip()

    assert real_git(tmp_path).blob_id(repo, content) == hashed
    assert len(hashed) == (64 if object_format == "sha256" else 40)
    assert hashed == getattr(hashlib, object_format)(
        b"blob %d\0" % len(content) + content
    ).hexdigest()

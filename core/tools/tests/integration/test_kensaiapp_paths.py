"""Layer-2 tests of `kensaiapp_paths`: whose markers these are, over real folders and real git."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.kensaiapp_paths import is_kensaiapp_path, repo_prefix

_GIT = CommandLineGit(
    runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
)
_FILES = DiskMarkerFiles()


@pytest.mark.parametrize("instance, path, expected", [
    (True, "core/tools/x.py", True),
    (True, ".claude/hooks/x.py", True),
    (True, "skills/pm/.claude/skills/s/SKILL.md", True),
    (True, "system/loaders/pm.md", True),
    (True, "products/app/app/__init__.py", False),
    (True, "docs/findings/f.md", False),
    (True, "corefoo/x.py", False),
    (True, "x.py", False),
    (False, "core/tools/x.py", False),
    (False, "app/__init__.py", False),
])
def test_is_kensaiapp_path_reads_the_instance_and_the_layer(tmp_path, instance, path, expected):
    if instance:
        (tmp_path / "kensaiapp.md").write_text("# an instance\n")

    assert is_kensaiapp_path(
        str(tmp_path), path, git=_GIT, files=_FILES
    ) is expected


def test_a_linked_kensaiapp_md_counts_and_a_folder_of_that_name_does_not(tmp_path):
    linked = tmp_path / "linked"
    linked.mkdir()
    real = tmp_path / "real-identity.md"
    real.write_text("# an instance\n")
    (linked / "kensaiapp.md").symlink_to(real)
    folder = tmp_path / "folder"
    (folder / "kensaiapp.md").mkdir(parents=True)

    assert is_kensaiapp_path(str(linked), "core/x.py", git=_GIT, files=_FILES) is True
    assert is_kensaiapp_path(str(folder), "core/x.py", git=_GIT, files=_FILES) is False


def test_a_subfolder_path_is_judged_from_the_top_and_a_path_through_dot_dot_where_it_lands(
    tmp_path,
):
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    (tmp_path / "kensaiapp.md").write_text("# an instance\n")
    product = tmp_path / "products" / "app"
    product.mkdir(parents=True)

    def judged(path: str) -> bool:
        return is_kensaiapp_path(str(product), path, git=_GIT, files=_FILES)

    assert judged("core/x.py") is True
    assert judged("products/../core/x.py") is True
    assert judged("core/../products/app/x.py") is False
    assert repo_prefix(str(product), git=_GIT) == "products/app/"


def test_in_no_repository_a_missing_folder_and_a_file_nothing_is_kensaiapps_and_the_prefix_is_empty(
    tmp_path,
):
    unrelated = tmp_path / "no-repository"
    unrelated.mkdir()
    plain_file = tmp_path / "f.txt"
    plain_file.write_text("x\n")

    for repo in (unrelated, tmp_path / "missing", plain_file):
        assert is_kensaiapp_path(str(repo), "core/x.py", git=_GIT, files=_FILES) is False
        assert repo_prefix(str(repo), git=_GIT) == ""

"""Layer-2 tests of `marker_report`: what `markers` judges and refuses, on real git."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.marker_at_ref import UnknownRefError
from kensai.domain.commit_builder.marker_report import _changed_paths, moved_markers_report

from test_commit_builder_support import _base_sha, _init_repo, _stage

_GIT = CommandLineGit(
    runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
)
_FILES = DiskMarkerFiles()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True)


def _repo_with_a_module(repo: Path, version: str = "1.0.0") -> None:
    _init_repo(repo)
    (repo / "a.py").write_text(f'__version__ = "{version}"\n')
    _stage(repo, "a.py")
    _git(repo, "commit", "-q", "-m", "add a.py")


def test_changed_paths_counts_an_unstaged_edit(tmp_path):
    _repo_with_a_module(tmp_path)
    (tmp_path / "a.py").write_text('__version__ = "1.0.1"\n')

    assert _changed_paths(str(tmp_path), "HEAD", git=_GIT) == ["a.py"]


def test_changed_paths_leaves_an_untracked_file_out(tmp_path):
    _repo_with_a_module(tmp_path)
    (tmp_path / "new.py").write_text("x = 1\n")

    assert _changed_paths(str(tmp_path), "HEAD", git=_GIT) == []


def test_changed_paths_gives_a_rename_as_two_paths(tmp_path):
    _repo_with_a_module(tmp_path)
    _git(tmp_path, "mv", "a.py", "b.py")

    assert _changed_paths(str(tmp_path), "HEAD", git=_GIT) == ["a.py", "b.py"]


def test_changed_paths_gives_none_for_an_unknown_ref(tmp_path):
    _repo_with_a_module(tmp_path)
    (tmp_path / "a.py").write_text('__version__ = "1.0.1"\n')

    assert _changed_paths(str(tmp_path), "not-a-real-ref", git=_GIT) == []


def test_a_moved_markers_report_leaves_out_a_products_file(tmp_path):
    product = tmp_path / "product"
    instance = tmp_path / "instance"
    for repo in (product, instance):
        repo.mkdir()
        _repo_with_a_module(repo)
    (instance / "kensaiapp.md").write_text("# an instance\n")
    (instance / "core").mkdir()
    (instance / "core" / "x.py").write_text('__version__ = "1.0.0"\n')
    _stage(instance, "kensaiapp.md", "core/x.py")
    _git(instance, "commit", "-q", "-m", "make it an instance")
    for repo, name in ((product, "a.py"), (instance, "core/x.py")):
        (repo / name).write_text('__version__ = "2.0.0"\n')

    product_report = moved_markers_report(
        str(product), _base_sha(product), git=_GIT, files=_FILES
    )
    instance_report = moved_markers_report(
        str(instance), _base_sha(instance), git=_GIT, files=_FILES
    )

    assert product_report == ("", 0)
    assert instance_report == ("core/x.py: 1.0.0 -> 2.0.0", 1)


def test_a_moved_markers_report_refuses_an_unknown_ref_by_name(tmp_path):
    _repo_with_a_module(tmp_path)

    with pytest.raises(UnknownRefError) as refused:
        moved_markers_report(str(tmp_path), "not-a-real-ref", git=_GIT, files=_FILES)

    assert "'not-a-real-ref'" in str(refused.value)

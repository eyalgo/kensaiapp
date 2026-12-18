"""Layer-2 tests of `GitMarkerObserver`: what the branch marker guard learns from a real
repository, through the shared git port and the disk's marker files."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.copy_check import CopyCheck
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver

from test_commit_builder_support import _commit_all, _git_out, _head, _init_repo


def _observer() -> GitMarkerObserver:
    git = CommandLineGit(
        runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
    )
    return GitMarkerObserver(git=git, files=DiskMarkerFiles())


def test_the_observer_reads_a_files_text_the_same_at_a_ref_and_in_the_tree(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "crlf.py").write_bytes(b'__version__ = "1.3.0"\r\nfirst = 1\r\n')
    (tmp_path / "binary.py").write_bytes(b"\xff\xfe\x00")
    _commit_all(tmp_path, "add both files")
    observer = _observer()
    repo = str(tmp_path)

    at_ref = observer.text_at_ref(repo, "crlf.py", "HEAD")

    assert at_ref == '__version__ = "1.3.0"\nfirst = 1\n'
    assert observer.text_in_tree(repo, "crlf.py") == at_ref
    assert observer.text_at_ref(repo, "absent.py", "HEAD") is None
    assert observer.text_in_tree(repo, "absent.py") is None
    assert observer.text_at_ref(repo, "binary.py", "HEAD") is None
    assert observer.text_in_tree(repo, "binary.py") is None


def test_the_observer_reads_a_lone_carriage_return_as_a_newline_at_a_ref_and_in_the_tree(tmp_path):
    """I-10: a lone `\\r` is a line end too, at a ref and in the working tree alike."""
    _init_repo(tmp_path)
    (tmp_path / "old_mac.py").write_bytes(b'__version__ = "1.3.0"\rfirst = 1\r')
    _commit_all(tmp_path, "add the file")
    observer = _observer()
    repo = str(tmp_path)

    at_ref = observer.text_at_ref(repo, "old_mac.py", "HEAD")

    assert at_ref == '__version__ = "1.3.0"\nfirst = 1\n'
    assert observer.text_in_tree(repo, "old_mac.py") == at_ref


def test_the_observer_names_the_checked_out_branch_and_none_when_detached(tmp_path):
    branch = _init_repo(tmp_path)
    observer = _observer()

    assert observer.current_branch(str(tmp_path)) == branch

    _git_out(tmp_path, "checkout", "-q", "--detach")
    assert observer.current_branch(str(tmp_path)) is None


def test_resolves_is_false_for_a_revision_that_names_no_commit_and_true_for_an_annotated_tag(
    tmp_path,
):
    _init_repo(tmp_path)
    _git_out(tmp_path, "-c", "user.name=T", "-c", "user.email=t@example.com",
             "tag", "-a", "-m", "annotated", "v1")
    observer = _observer()
    repo = str(tmp_path)

    assert observer.resolves(repo, "v1") is True
    assert observer.resolves(repo, "HEAD") is True
    for revision in ("no-such-name", "", "-x", "HEAD^{tree}", "HEAD:seed.txt"):
        assert observer.resolves(repo, revision) is False, revision
    assert observer.resolves(str(tmp_path / "not-there"), "HEAD") is False


def test_merge_base_is_none_for_a_branch_with_no_common_history(tmp_path):
    base = _init_repo(tmp_path)
    observer = _observer()
    assert observer.merge_base(str(tmp_path), base) == _head(tmp_path)

    _git_out(tmp_path, "checkout", "-q", "--orphan", "unrelated")
    _git_out(tmp_path, "-c", "user.name=T", "-c", "user.email=t@example.com",
             "commit", "-q", "--allow-empty", "-m", "a root of its own")

    assert observer.merge_base(str(tmp_path), base) is None


def test_changes_lists_what_the_branch_changed_against_the_working_tree(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "marked.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    base = _commit_all(tmp_path, "add the marked file")
    observer = _observer()
    assert observer.changes(str(tmp_path), base) == []

    (tmp_path / "marked.py").write_text('__version__ = "2.0.0"\n', encoding="utf-8")

    assert observer.changes(str(tmp_path), base) == [("M", "marked.py", None)]


def test_staged_bytes_are_what_the_index_holds_not_a_later_unstaged_edit(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "added.py").write_bytes(b'__version__ = "1.0.0"\r\n')
    _git_out(tmp_path, "add", "added.py")
    (tmp_path / "added.py").write_bytes(b'__version__ = "9.9.9"\n')
    observer = _observer()

    assert observer.staged_bytes(str(tmp_path), "added.py") == b'__version__ = "1.0.0"\r\n'
    assert observer.staged_bytes(str(tmp_path), "never-staged.py") is None


def test_copy_check_judges_a_file_against_the_declared_sources(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    _init_repo(source)
    (source / "lib.py").write_bytes(b'__version__ = "3.1.4"\r\nx = 1\r\n')
    commit = _commit_all(source, "the file to be copied")
    observer = _observer()
    sources = [(str(source), commit)]

    matched = observer.copy_check(b'__version__ = "3.1.4"\r\nx = 1\r\n', sources)
    different = observer.copy_check(b'__version__ = "3.1.4"\nx = 1\n', sources)
    gone = observer.copy_check(b"anything", [(str(tmp_path / "not-there"), commit)])

    assert matched == (CopyCheck.MATCHED, None)
    assert different == (CopyCheck.NO_MATCH, None)
    assert gone == (CopyCheck.UNRESOLVABLE, (str(tmp_path / "not-there"), commit))


def test_is_file_answers_for_a_working_tree_path(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "folder").mkdir()
    observer = _observer()

    assert observer.is_file(tmp_path / "a.py") is True
    assert observer.is_file(tmp_path / "folder") is False
    assert observer.is_file(tmp_path / "absent.py") is False


def test_a_marker_is_read_at_a_ref_and_in_the_tree(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "marked.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
    base = _commit_all(tmp_path, "add the marked file")
    (tmp_path / "marked.py").write_text('__version__ = "1.2.4"\n', encoding="utf-8")
    observer = _observer()

    assert observer.marker_at_ref(str(tmp_path), "marked.py", base) == ("python", "1.2.3")
    assert observer.marker_in_tree(str(tmp_path), "marked.py") == ("python", "1.2.4")
    assert observer.marker_in_tree(str(tmp_path), "absent.py") is None


@pytest.mark.parametrize("path", ["core/x.py", "elsewhere/x.py"])
def test_a_path_is_kensaiapps_only_inside_an_instance_tree(tmp_path, path):
    _init_repo(tmp_path)

    assert _observer().is_kensaiapp_path(str(tmp_path), path) is path.startswith("core/")

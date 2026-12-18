"""Layer-2 tests of `marker_at_ref`: a marker as it stood at a commit, over a real repository."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.marker_at_ref import UnknownRefError, locate_marker_at_ref
from kensai.domain.commit_builder.marker_location import locate_marker

from test_commit_builder_support import _base_sha, _init_repo, _stage

_GIT = CommandLineGit(
    runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
)
_READ_TEXT = DiskMarkerFiles().read_text


def _write_binary(path: Path) -> None:
    path.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00not utf-8")


# ── Task 1 — resolve a marker as it stood at a ref (`locate_marker_at_ref`) ─
# station `2026-09-08_the-builder-answers-what-a-branch-moved`, Reached-when 3:
# the base-side answer is `locate_marker` run against the blob at that ref,
# never re-implemented.

def test_locate_marker_at_ref_answers_the_marker_as_it_stood_there(tmp_path):
    _init_repo(tmp_path)
    target = tmp_path / "a.py"
    target.write_text('__version__ = "1.0.0"\n')
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.py"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add a.py at 1.0.0"],
        check=True,
    )
    first_sha = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    target.write_text('__version__ = "2.0.0"\n')
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.py"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "bump a.py to 2.0.0"],
        check=True,
    )

    located = locate_marker_at_ref(str(tmp_path), "a.py", first_sha, git=_GIT)

    assert located == ("python", 0, "1.0.0")


def test_locate_marker_at_ref_never_re_derives_locate_markers_answer(tmp_path):
    """The whole point of task 1 is that the base-side read goes *through*
    `locate_marker`, never a second implementation of its logic. Pinned by
    byte-identical equality against `locate_marker`'s own answer for the
    same bytes read directly, not merely by the `git diff` gate on the
    function bodies."""
    _init_repo(tmp_path)
    target = tmp_path / "deep.md"
    content = '---\ntitle: x\nkind: y\nnote: z\nversion: "4.5.6"\n---\n# Body\n'
    target.write_text(content)
    subprocess.run(["git", "-C", str(tmp_path), "add", "deep.md"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add deep.md"], check=True,
    )
    ref = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    located = locate_marker_at_ref(str(tmp_path), "deep.md", ref, git=_GIT)

    twin = tmp_path / "twin.md"
    twin.write_text(content)
    assert located == locate_marker(twin, read_marker_text=_READ_TEXT)


def test_locate_marker_at_ref_answers_no_marker_for_a_path_absent_at_that_ref(tmp_path):
    _init_repo(tmp_path)
    first_sha = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    new_file = tmp_path / "new.py"
    new_file.write_text('__version__ = "1.0.0"\n')
    subprocess.run(["git", "-C", str(tmp_path), "add", "new.py"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add new.py"], check=True,
    )

    located = locate_marker_at_ref(str(tmp_path), "new.py", first_sha, git=_GIT)

    assert located is None


def test_locate_marker_at_ref_refuses_an_unresolvable_ref_by_name(tmp_path):
    _init_repo(tmp_path)

    with pytest.raises(UnknownRefError) as exc_info:
        locate_marker_at_ref(str(tmp_path), "a.py", "not-a-real-ref", git=_GIT)

    assert "not-a-real-ref" in str(exc_info.value)


def test_locate_marker_at_ref_answers_no_marker_for_a_binary_blob(tmp_path):
    """The base side meets the same set: `locate_marker_at_ref`'s own
    contract is "a question about the past gets an answer, not a traceback",
    and a blob that is not decodable text carries no marker."""
    _init_repo(tmp_path)
    _write_binary(tmp_path / "logo.png")
    _stage(tmp_path, "logo.png")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add logo.png"], check=True,
    )
    ref = _base_sha(tmp_path)

    assert locate_marker_at_ref(str(tmp_path), "logo.png", ref, git=_GIT) is None


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True)


def _commit_file(repo: Path, name: str, content: bytes) -> str:
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    _stage(repo, name)
    _git(repo, "commit", "-q", "-m", f"add {name}")
    return _base_sha(repo)


@pytest.mark.parametrize("ref", [
    "not-a-real-ref",
    "",
    "-x",
    "HEAD^{tree}",
    "HEAD:a.py",
], ids=["unknown", "empty", "dash", "tree", "file-content"])
def test_an_unknown_ref_an_empty_one_a_dash_ref_a_tree_and_a_files_content_are_refused_by_name(
    tmp_path, ref
):
    _init_repo(tmp_path)
    _commit_file(tmp_path, "a.py", b'__version__ = "1.0.0"\n')

    with pytest.raises(UnknownRefError) as refused:
        locate_marker_at_ref(str(tmp_path), "a.py", ref, git=_GIT)

    assert repr(ref) in str(refused.value)


def test_a_repo_in_no_repository_a_missing_folder_and_a_file_refuse_the_ref_by_name(tmp_path):
    plain_file = tmp_path / "f.txt"
    plain_file.write_text("x\n")
    unrelated = tmp_path / "no-repository"
    unrelated.mkdir()

    for repo in (unrelated, tmp_path / "missing", plain_file):
        with pytest.raises(UnknownRefError) as refused:
            locate_marker_at_ref(str(repo), "a.py", "main", git=_GIT)

        assert "'main'" in str(refused.value)


def test_an_annotated_tag_answers_as_its_commit(tmp_path):
    _init_repo(tmp_path)
    _commit_file(tmp_path, "a.py", b'__version__ = "1.0.0"\n')
    _git(tmp_path, "tag", "-a", "v1", "-m", "the first release")
    _commit_file(tmp_path, "a.py", b'__version__ = "2.0.0"\n')

    assert locate_marker_at_ref(str(tmp_path), "a.py", "v1", git=_GIT) == ("python", 0, "1.0.0")


@pytest.mark.parametrize("newline", [b"\r\n", b"\r"], ids=["crlf", "cr"])
def test_crlf_and_cr_at_the_ref_are_read_as_newlines(tmp_path, newline):
    _init_repo(tmp_path)
    content = newline.join([b"first", b"second", b'__version__ = "1.0.0"', b""])
    ref = _commit_file(tmp_path, "a.py", content)

    assert locate_marker_at_ref(str(tmp_path), "a.py", ref, git=_GIT) == ("python", 2, "1.0.0")


def test_a_path_that_is_a_folder_at_the_ref_has_no_marker(tmp_path):
    _init_repo(tmp_path)
    ref = _commit_file(tmp_path, "pkg/a.py", b'__version__ = "1.0.0"\n')

    assert locate_marker_at_ref(str(tmp_path), "pkg", ref, git=_GIT) is None

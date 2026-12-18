"""Layer-2 tests of `marker_bump`: a `--bump` spec judged over real folders and real git."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.marker_bump import bump_refusal

from test_commit_builder_support import _scope_repo

_GIT = CommandLineGit(
    runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
)
_FILES = DiskMarkerFiles()


def test_merge_refuses_a_bump_that_climbs_out_of_a_layer(tmp_path, capsys):
    _scope_repo(
        tmp_path, {"products/app/app/__init__.py": '__version__ = "1.0.0"\n'}, instance=True
    )

    refusal = bump_refusal(
        str(tmp_path), ["core/../products/app/app/__init__.py=minor"], git=_GIT, files=_FILES
    )

    assert refusal is not None and "not a kensaiapp artifact" in refusal


_NOT_KENSAIAPPS = (
    "not a kensaiapp artifact: a marker --bump moves sits under core/, .claude/, skills/ or "
    "system/ of an instance (one holding kensaiapp.md); a product's version is its own content, "
    "set by the change that needs it"
)
_NO_MARKER = (
    "no version marker in any of the five forms (frontmatter `version:`, `__version__`, "
    "`// Version:`, `# Version:`, a `plugin.json`'s `\"version\"`): absent file, or no marker line"
)
_NO_LEVEL = "expected <path>=<level>, level one of ['major', 'minor', 'patch']"


def test_every_bad_entry_is_named_with_its_own_reason_and_a_good_one_is_not(tmp_path):
    _scope_repo(tmp_path, {
        "core/good.py": '__version__ = "1.0.0"\n',
        "core/short.md": '---\nversion: "1.0"\n---\n',
        "core/plain.md": "no marker\n",
        "docs/guide.md": '---\nversion: "1.0.0"\n---\n',
    }, instance=True)
    reasons = {
        "core/good.py": _NO_LEVEL,
        "core/good.py=huge": _NO_LEVEL,
        "=patch": _NO_LEVEL,
        "docs/guide.md=patch": _NOT_KENSAIAPPS,
        "core/absent.md=patch": _NO_MARKER,
        "core/plain.md=patch": _NO_MARKER,
        "core/short.md=patch": "its version '1.0' is not X.Y.Z",
    }

    refusal = bump_refusal(
        str(tmp_path), ["core/good.py=patch", *reasons], git=_GIT, files=_FILES
    )

    assert refusal == "\n".join([
        "commit_builder: refusing to merge — unusable --bump:",
        *[f"  {spec} — {reason}" for spec, reason in reasons.items()],
    ])


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _repo_where_only_the_branch_holds_a_file(tmp_path: Path) -> None:
    """An instance on `main` with a `core/` folder, and `core/new.py` on `feature` alone."""
    _scope_repo(tmp_path, {"core/seed.py": '__version__ = "1.0.0"\n'}, instance=True)
    (tmp_path / "core/new.py").write_text('__version__ = "1.0.0"\n')
    _git(tmp_path, "add", "core/new.py")
    _git(tmp_path, "commit", "-q", "-m", "the branch adds a file")
    _git(tmp_path, "checkout", "-q", "main")


@pytest.mark.parametrize("repo_folder, path, found", [
    ("", "core/new.py", True),
    ("", "./core/new.py", True),
    ("", "core/../core/new.py", False),
    ("core", "./new.py", True),
    ("core", "../core/new.py", True),
    ("core", "new.py", False),
])
def test_bump_refusal_on_a_file_only_the_branch_holds_for_each_of_the_six_spellings(
    tmp_path, repo_folder, path, found
):
    _repo_where_only_the_branch_holds_a_file(tmp_path)
    repo = str(tmp_path / repo_folder) if repo_folder else str(tmp_path)

    refusal = bump_refusal(repo, [f"{path}=patch"], "feature", git=_GIT, files=_FILES)

    if found:
        assert refusal is None
    else:
        assert refusal is not None and "no version marker in any of the five forms" in refusal


@pytest.mark.parametrize("held", ["a-file-with-no-marker", "a-folder"])
def test_a_path_the_target_already_holds_is_never_read_from_the_branch(tmp_path, held):
    _repo_where_only_the_branch_holds_a_file(tmp_path)
    if held == "a-folder":
        (tmp_path / "core/new.py").mkdir()
    else:
        (tmp_path / "core/new.py").write_text("no marker\n")

    refusal = bump_refusal(
        str(tmp_path), ["core/new.py=patch"], "feature", git=_GIT, files=_FILES
    )

    assert refusal is not None and _NO_MARKER in refusal


@pytest.mark.parametrize("branch", ["no-such-branch", "-x"])
def test_a_branch_that_does_not_resolve_and_a_dash_branch_are_refused_as_having_no_marker(
    tmp_path, branch
):
    _repo_where_only_the_branch_holds_a_file(tmp_path)

    refusal = bump_refusal(
        str(tmp_path), ["core/new.py=patch"], branch, git=_GIT, files=_FILES
    )

    assert refusal is not None and "no version marker in any of the five forms" in refusal


def test_in_no_repository_a_missing_folder_and_a_file_the_path_is_refused_as_not_kensaiapp(
    tmp_path,
):
    a_file = tmp_path / "a-file"
    a_file.write_text("text\n")
    places = [tmp_path / "no-repository", tmp_path / "missing", a_file]
    (tmp_path / "no-repository").mkdir()

    for place in places:
        refusal = bump_refusal(
            str(place), ["core/x.py=patch"], None, git=_GIT, files=_FILES
        )

        assert refusal is not None and "not a kensaiapp artifact" in refusal, place

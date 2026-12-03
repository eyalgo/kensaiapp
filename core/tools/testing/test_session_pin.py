"""The pin a test session makes, built over hosts the cases write themselves.

No case starts git. A work-tree host is a folder holding the files of a committed index sample and
that sample as its `.git/index`; `kensai/domain/test_git_index.py` records how git made it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import pin
from kensai.domain.git_index import index_paths
from testing.session_pin import make_session_pin

_INDEX = (
    Path(__file__).parents[1] / "kensai/domain/test_data/git_index/v2.index"
).read_bytes()
_LINK = ".claude/link"
# What the sample tracks under the pinned names. It also tracks `README.md`,
# `core-extra/sibling.txt` and `docs/outside.md`.
_TRACKED = {
    _LINK,
    ".claude/settings.json",
    ".python-version",
    "core/a.py",
    "core/tools/b.py",
    "pyproject.toml",
    "skills/café/ñ.md",
    "skills/x/SKILL.md",
}


def _write(root: Path, relpath: str, text: str) -> None:
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _host(root: Path) -> Path:
    """A host holding the sample's files, an untracked file, a file its `.gitignore` names and
    a root file the sample does not track. It has no `.git`."""
    for relpath in index_paths(_INDEX):
        if relpath != _LINK:
            _write(root, relpath, f"{relpath}\n")
    (root / _LINK).symlink_to("../core")
    _write(root, ".gitignore", "*.log\n")
    _write(root, "core/new.py", "untracked\n")
    _write(root, "core/ignored.log", "ignored\n")
    _write(root, "uv.lock", "untracked root file\n")
    return root


def _work_tree_host(root: Path, index: bytes = _INDEX) -> Path:
    host = _host(root)
    (host / ".git").mkdir()
    (host / ".git" / "index").write_bytes(index)
    return host


# Every file and link of `_host` under the three trees and among the root files.
_EVERY_PINNED_FILE = _TRACKED | {"core/new.py", "core/ignored.log", "uv.lock"}


def _held(root: Path) -> set[str]:
    """Every file and link under `root`, by its relpath."""
    return {
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_symlink() or path.is_file()
    }


@pytest.fixture
def pins_home(tmp_path):
    home = tmp_path / "pins"
    home.mkdir()
    return home


def test_a_work_tree_session_pin_holds_what_git_would_list(tmp_path, pins_home):
    host = _work_tree_host(tmp_path / "host")
    (host / "core" / "a.py").write_text("edited\n")

    made = make_session_pin(host, pins_home)

    assert made.root.parent == pins_home
    assert _held(made.root) == _EVERY_PINNED_FILE - {"core/ignored.log"} | {"pin.json"}
    assert (made.root / "core" / "a.py").read_text() == "edited\n"
    assert (made.root / "core" / "new.py").read_text() == "untracked\n"
    assert os.readlink(made.root / _LINK) == "../core"


def test_a_tracked_file_gone_from_disk_is_left_out_of_the_session_pin(tmp_path, pins_home):
    host = _work_tree_host(tmp_path / "host")
    (host / "core" / "a.py").unlink()

    made = make_session_pin(host, pins_home)

    assert not (made.root / "core" / "a.py").exists()
    assert (made.root / "core" / "tools" / "b.py").is_file()


@pytest.mark.parametrize("build", [_work_tree_host, _host], ids=["work-tree", "no-git"])
def test_the_session_pin_records_no_source_head(tmp_path, pins_home, build):
    host = build(tmp_path / "host")

    made = make_session_pin(host, pins_home)

    assert made.source_head is None
    assert "source_head" not in json.loads((made.root / "pin.json").read_text())


def test_a_host_without_git_files_is_pinned_whole(tmp_path, pins_home):
    host = _host(tmp_path / "host")

    made = make_session_pin(host, pins_home)

    assert _held(made.root) == _EVERY_PINNED_FILE | {"pin.json"}


def test_an_unreadable_index_pins_the_host_whole(tmp_path, pins_home):
    host = _work_tree_host(tmp_path / "host", index=b"not an index")

    made = make_session_pin(host, pins_home)

    assert _held(made.root) == _EVERY_PINNED_FILE | {"pin.json"}


@pytest.mark.parametrize("build", [_work_tree_host, _host], ids=["work-tree", "no-git"])
def test_nothing_outside_the_trees_and_root_files_sits_beside_the_manifest(
    tmp_path, pins_home, build
):
    host = build(tmp_path / "host")
    _write(host, "system/untracked.md", "outside\n")

    made = make_session_pin(host, pins_home)

    assert {entry.name for entry in made.root.iterdir()} == {*pin.PINNED_NAMES, "pin.json"}


@pytest.mark.parametrize("build", [_work_tree_host, _host], ids=["work-tree", "no-git"])
def test_a_host_reached_through_a_link_records_its_real_path(tmp_path, pins_home, build):
    host = build(tmp_path / "host")
    (tmp_path / "way-in").symlink_to(host)

    made = make_session_pin(tmp_path / "way-in", pins_home)

    found = pin.of_core(made.core)
    assert found == made
    assert found.source_host_root == host.resolve()
    assert (made.root / "core" / "new.py").is_file()

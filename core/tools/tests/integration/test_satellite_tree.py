"""`DiskSatelliteTree` against the real disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from kensai.adapters.satellite_tree import DiskSatelliteTree


@pytest.fixture
def tree() -> DiskSatelliteTree:
    return DiskSatelliteTree()


def _file(path: Path, text: str = "x") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _link(path: Path, target: Path) -> Path:
    path.symlink_to(target)
    return path


def test_is_link_is_true_for_a_link_and_false_for_what_it_points_at(tree, tmp_path):
    target = _file(tmp_path / "target")
    link = _link(tmp_path / "link", target)

    assert tree.is_link(link) is True
    assert tree.is_link(target) is False


def test_is_directory_follows_a_link_to_a_directory(tree, tmp_path):
    (tmp_path / "folder").mkdir()
    link = _link(tmp_path / "link", tmp_path / "folder")

    assert tree.is_link(link) is True
    assert tree.is_directory(link) is True
    assert tree.is_present(link) is True
    assert tree.is_file(link) is False


def test_is_file_follows_a_link_to_a_file(tree, tmp_path):
    link = _link(tmp_path / "link", _file(tmp_path / "target"))

    assert tree.is_file(link) is True
    assert tree.is_directory(link) is False


def test_a_dangling_link_is_present_and_a_link_but_neither_file_nor_directory(tree, tmp_path):
    link = _link(tmp_path / "link", tmp_path / "nothing")

    assert tree.is_present(link) is True
    assert tree.is_link(link) is True
    assert tree.is_file(link) is False
    assert tree.is_directory(link) is False


def test_is_present_is_false_where_nothing_is(tree, tmp_path):
    assert tree.is_present(tmp_path / "nothing") is False


def test_names_lists_every_name_inside_dot_names_included(tree, tmp_path):
    _file(tmp_path / "a")
    _file(tmp_path / ".hidden")
    (tmp_path / "folder").mkdir()
    _file(tmp_path / "folder" / "deeper")

    assert sorted(tree.names(tmp_path)) == [".hidden", "a", "folder"]


def test_read_text_reads_utf8(tree, tmp_path):
    path = tmp_path / "text"
    path.write_bytes("roster — épsilon\n".encode("utf-8"))

    assert tree.read_text(path) == "roster — épsilon\n"


def test_resolved_follows_a_chain_of_links(tree, tmp_path):
    target = _file(tmp_path / "target")
    last = _link(tmp_path / "second", _link(tmp_path / "first", target))

    assert tree.resolved(last) == target.resolve()


def test_home_expanded_reads_a_leading_tilde_as_home(tree, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    assert tree.home_expanded("~/work") == tmp_path / "work"
    assert tree.home_expanded("/abs/~path") == Path("/abs/~path")

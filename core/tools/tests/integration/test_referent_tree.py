"""`DiskReferentTree` against the real disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from kensai.adapters.referent_tree import DiskReferentTree


@pytest.fixture
def tree() -> DiskReferentTree:
    return DiskReferentTree()


def _file(path: Path, text: str = "x") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_is_file_follows_a_link_to_a_file(tree, tmp_path):
    target = _file(tmp_path / "target")
    link = tmp_path / "link"
    link.symlink_to(target)

    assert tree.is_file(link) is True


def test_is_directory_follows_a_link_to_a_directory(tree, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)

    assert tree.is_directory(link) is True


def test_is_file_and_is_directory_are_false_for_a_dangling_link(tree, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "nothing")

    assert tree.is_file(link) is False
    assert tree.is_directory(link) is False


def test_is_file_and_is_directory_are_false_for_nothing_at_the_path(tree, tmp_path):
    assert tree.is_file(tmp_path / "nothing") is False
    assert tree.is_directory(tmp_path / "nothing") is False


def test_is_file_is_false_for_a_directory_and_is_directory_is_false_for_a_file(tree, tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    file = _file(tmp_path / "file")

    assert tree.is_file(folder) is False
    assert tree.is_directory(file) is False


def test_names_gives_dot_names_links_and_folders(tree, tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    _file(folder / ".hidden")
    (folder / "link").symlink_to(tmp_path)
    (folder / "sub").mkdir()

    assert sorted(tree.names(folder)) == [".hidden", "link", "sub"]


def test_names_raises_for_a_missing_folder(tree, tmp_path):
    with pytest.raises(FileNotFoundError):
        tree.names(tmp_path / "nothing")


def test_names_raises_for_a_file(tree, tmp_path):
    file = _file(tmp_path / "file")

    with pytest.raises(NotADirectoryError):
        tree.names(file)


def test_read_text_turns_windows_line_endings_into_newlines(tree, tmp_path):
    file = tmp_path / "file"
    file.write_bytes(b"a\r\nb\rc\n")

    assert tree.read_text(file) == "a\nb\nc\n"


def test_read_text_follows_a_link(tree, tmp_path):
    target = _file(tmp_path / "target", "the text")
    link = tmp_path / "link"
    link.symlink_to(target)

    assert tree.read_text(link) == "the text"


def test_read_text_raises_file_not_found_for_an_absent_file(tree, tmp_path):
    with pytest.raises(FileNotFoundError):
        tree.read_text(tmp_path / "nothing")


def test_read_text_raises_unicode_decode_error_for_bytes_that_are_not_utf_8(tree, tmp_path):
    file = tmp_path / "file"
    file.write_bytes(b"\xff")

    with pytest.raises(UnicodeDecodeError):
        tree.read_text(file)


def test_resolved_follows_links_and_dotdot(tree, tmp_path):
    real = tmp_path / "real"
    (real / "inner").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real)

    assert tree.resolved(link / "inner" / "..") == real.resolve()


def test_resolved_answers_for_a_path_where_nothing_is(tree, tmp_path):
    absent = Path("nothing") / "deeper"

    assert tree.resolved(tmp_path / absent) == tmp_path.resolve() / absent


def test_a_relative_path_is_read_from_the_working_directory(tree, tmp_path, monkeypatch):
    _file(tmp_path / "name")
    monkeypatch.chdir(tmp_path)

    assert tree.is_file(Path("name")) is True

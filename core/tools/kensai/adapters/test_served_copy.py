"""Tests of the real copy writer, `TemporaryCopyWriter`, over real files in `tmp_path`."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from kensai.adapters.served_copy import TemporaryCopyWriter
from kensai.ports.served_copy import CopyWriter

NOT_UTF8 = b"\xff\xfe\x00served\r\n"


def test_two_new_roots_are_different_empty_copy_folders(tmp_path: Path):
    writer = TemporaryCopyWriter(tmp_path)

    first, second = writer.new_root(), writer.new_root()

    assert isinstance(writer, CopyWriter)
    assert first != second
    assert first.parent != second.parent
    for root in (first, second):
        assert root.name == "copy"
        assert root.is_dir() and list(root.iterdir()) == []
        assert root.parent.name.startswith("kensaiapp-served-skills-")
        assert root.parent.parent == tmp_path
        assert [entry.name for entry in root.parent.iterdir()] == ["copy"]


def test_written_bytes_equal_the_bytes_handed_in(tmp_path: Path):
    writer = TemporaryCopyWriter(tmp_path)
    root = writer.new_root()

    writer.write(root, PurePosixPath("ad-hoc-plan/references/deep/file.bin"), NOT_UTF8)

    assert (root / "ad-hoc-plan" / "references" / "deep" / "file.bin").read_bytes() == NOT_UTF8


def test_a_second_write_to_one_path_is_refused(tmp_path: Path):
    writer = TemporaryCopyWriter(tmp_path)
    root = writer.new_root()
    relative = PurePosixPath("development-plan/SKILL.md")
    writer.write(root, relative, b"first")

    with pytest.raises(FileExistsError):
        writer.write(root, relative, b"second")

    assert (root / relative).read_bytes() == b"first"

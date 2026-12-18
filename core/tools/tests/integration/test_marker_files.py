"""Layer-2 tests of the disk's `MarkerFiles`, over real files under `tmp_path`."""

from __future__ import annotations

import os
import stat

import pytest

from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.ports.marker_files import MarkerFiles


def test_the_disk_adapter_is_a_marker_files_port():
    assert isinstance(DiskMarkerFiles(), MarkerFiles)


def test_read_text_reads_crlf_and_cr_as_newlines(tmp_path):
    target = tmp_path / "f.txt"
    target.write_bytes(b"one\r\ntwo\rthree\n")

    assert DiskMarkerFiles().read_text(target) == "one\ntwo\nthree\n"


def test_read_text_follows_a_link(tmp_path):
    (tmp_path / "real.txt").write_text("held by the target\n")
    (tmp_path / "link.txt").symlink_to("real.txt")

    assert DiskMarkerFiles().read_text(tmp_path / "link.txt") == "held by the target\n"


def test_read_text_raises_os_error_for_a_missing_path(tmp_path):
    with pytest.raises(OSError):
        DiskMarkerFiles().read_text(tmp_path / "absent.txt")


def test_read_text_raises_os_error_for_a_folder(tmp_path):
    with pytest.raises(OSError):
        DiskMarkerFiles().read_text(tmp_path)


def test_read_text_raises_unicode_decode_error_for_bytes_that_are_not_utf8(tmp_path):
    target = tmp_path / "f.bin"
    target.write_bytes(b"\xff\xfe\x00")

    with pytest.raises(UnicodeDecodeError):
        DiskMarkerFiles().read_text(target)


def test_write_text_keeps_the_line_endings_the_text_has(tmp_path):
    target = tmp_path / "f.txt"

    DiskMarkerFiles().write_text(target, "a\r\nb\nc\r")

    assert target.read_bytes() == b"a\r\nb\nc\r"


def test_write_text_through_a_link_leaves_the_link_and_moves_its_target(tmp_path):
    (tmp_path / "real.txt").write_text("old\n")
    link = tmp_path / "link.txt"
    link.symlink_to("real.txt")

    DiskMarkerFiles().write_text(link, "new\n")

    assert link.is_symlink()
    assert os.readlink(link) == "real.txt"
    assert (tmp_path / "real.txt").read_text() == "new\n"


def test_write_text_keeps_the_mode_of_a_file_already_there(tmp_path):
    script = tmp_path / "run.sh"
    script.write_text("old\n")
    script.chmod(0o755)

    DiskMarkerFiles().write_text(script, "new\n")

    assert script.read_text() == "new\n"
    assert stat.S_IMODE(script.stat().st_mode) == 0o755


def test_is_file_and_exists_answer_for_a_link_a_dangling_link_a_folder_and_nothing(tmp_path):
    files = DiskMarkerFiles()
    (tmp_path / "real.txt").write_text("x\n")
    (tmp_path / "link.txt").symlink_to("real.txt")
    (tmp_path / "dangling.txt").symlink_to("nowhere.txt")
    (tmp_path / "folder").mkdir()

    def answers(name):
        return files.is_file(tmp_path / name), files.exists(tmp_path / name)

    assert answers("link.txt") == (True, True)
    assert answers("dangling.txt") == (False, False)
    assert answers("folder") == (False, True)
    assert answers("nothing") == (False, False)

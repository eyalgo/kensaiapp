"""Layer-1 tests of `marker_location`: the reader handed in is a stand-in.

The file's name carries its subject because pytest allows one file named `test_marker_location.py`
in a run, and the integration one has it.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.marker_location import locate_marker


def test_locate_marker_reads_the_text_its_reader_returns(tmp_path):
    """A reader returns the file's whole text, and the lookup reads that text —
    not the file on disk. The disk says 1.0.0 and the reader says 2.0.0, so a
    lookup that asked the reader and then read the file itself answers 1.0.0."""
    target = tmp_path / "tool.py"
    target.write_text('__version__ = "1.0.0"\n')

    def handed_reader(path: Path) -> str:
        return 'import os\n__version__ = "2.0.0"\n'

    located = locate_marker(target, read_marker_text=handed_reader)

    assert located == ("python", 1, "2.0.0")


def test_locate_marker_answers_none_when_its_reader_cannot_decode(tmp_path):
    """A reader raises `UnicodeDecodeError` for bytes that are not UTF-8, and the
    lookup answers that None in the same place it answers an unreadable file."""
    target = tmp_path / "blob.py"
    target.write_text('__version__ = "1.0.0"\n')

    def undecodable_reader(path: Path) -> str:
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    assert locate_marker(target, read_marker_text=undecodable_reader) is None


def test_a_form_feed_and_a_u2028_in_an_earlier_line_do_not_move_the_line_named(tmp_path):
    """Lines end at `\\n` alone. `splitlines()` would also break at a form feed and at U+2028,
    and the marker below them would be named three lines further down."""
    target = tmp_path / "tool.py"

    def reader_with_odd_breaks(path: Path) -> str:
        return 'first \x0c second \u2028 third\n__version__ = "1.0.0"\n'

    located = locate_marker(target, read_marker_text=reader_with_odd_breaks)

    assert located == ("python", 1, "1.0.0")

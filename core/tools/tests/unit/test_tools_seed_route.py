"""`seed_route`'s command reaches files, and dates a mark, only through what it is handed; and
the digest changes where its header says an added item takes over covered lines."""

from __future__ import annotations

import datetime
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

import seed_route
from kensai.ports.filesystem import FileSystem

_CWD = Path("/nowhere/project")
_DAY = datetime.date(2001, 2, 3)
_SEED = "# A seed\n\n## Stations\n\n- [ ] a — c\n  more\n"


def _files(text: str) -> FileSystem:
    files = create_autospec(FileSystem, spec_set=True, instance=True)
    files.read.return_value = text
    return files


def _run(args: list[str], files: FileSystem) -> int:
    return seed_route.run(args, files=files, cwd=_CWD, today=_DAY)


def _written_by_mark(text: str) -> str:
    files = _files(text)
    assert _run(["mark", "s.md"], files) == 0
    return files.write.call_args.args[1]


def test_digest_reads_the_seed_through_the_filesystem_it_is_handed(capsys):
    files = _files(_SEED)

    assert _run(["digest", "s.md"], files) == 0

    assert capsys.readouterr().out == seed_route.route_digest(_SEED) + "\n"
    assert files.mock_calls == [call.read(_CWD / "s.md")]


def test_mark_writes_through_the_filesystem_dated_with_the_day_it_is_handed():
    files = _files(_SEED)

    assert _run(["mark", "s.md"], files) == 0

    assert files.mock_calls == [
        call.read(_CWD / "s.md"),
        call.write(_CWD / "s.md", seed_route.mark(_SEED, _DAY)),
    ]


def test_a_seed_with_crlf_line_endings_is_marked_as_with_lf():
    assert _written_by_mark(_SEED.replace("\n", "\r\n")) == _written_by_mark(_SEED)


def test_a_seed_with_lone_cr_line_endings_is_marked_as_with_lf():
    assert _written_by_mark(_SEED.replace("\n", "\r")) == _written_by_mark(_SEED)


def test_a_seed_that_cannot_be_read_exits_1_naming_the_path_as_given(capsys):
    files = _files(_SEED)
    files.read.side_effect = FileNotFoundError

    assert _run(["mark", "s.md"], files) == 1

    assert capsys.readouterr().err == "seed_route: cannot read s.md\n"
    files.write.assert_not_called()


# THE ROUTE AND ITS DIGEST: an item added among the lines the digest covers for another item takes
# over the covered lines below it, so the digest changes (change_spec.md CP-2655, its example).
_COVERED = "# seed\n\n## Stations\n\n- [ ] a — c\n  more\n"


@pytest.mark.parametrize("inserted", ["- [~] x — c\n", "- [X] y — c\n"],
                         ids=["withdrawn", "other-character"])
def test_an_item_added_among_another_items_covered_lines_changes_the_digest(inserted):
    taken_over = _COVERED.replace("  more\n", inserted + "  more\n")

    assert seed_route.route_digest(taken_over) != seed_route.route_digest(_COVERED)

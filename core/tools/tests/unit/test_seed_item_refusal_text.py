"""Tests of the one line a refused commit is told for each refused item."""

from __future__ import annotations

import pytest

from kensai.domain.seed_item_judgment import RefusedItem
from kensai.domain.seed_item_refusal_text import printable, refusal_lines
from kensai.domain.seed_items import Malformation

UNREADABLE = (
    'shukuba-open cannot read this item, and a first line it reads is "- [ ] <slug> — <clause>" '
    "with the clause starting on that line"
)


def refused(*cases, line=4, box=" ", unreadable=False):
    return RefusedItem(line=line, box=box, malformations=cases, unreadable_by_open=unreadable)


@pytest.mark.parametrize(
    ("item", "reason"),
    [
        (
            refused(Malformation.UNKNOWN_BOX, box="X"),
            "the box is [X], and the grammar reads only [ ], [x] and [~]",
        ),
        (refused(Malformation.NOTHING_AFTER_BOX), "nothing follows the box"),
        (refused(Malformation.NO_SPACE_AFTER_BOX), "no space or tab follows the box"),
        (refused(Malformation.NO_NAME), "no name stands before the dash"),
        (refused(Malformation.NO_CLAUSE), "no clause follows the dash"),
        (
            refused(Malformation.OTHER_MARKER),
            'the box follows a marker other than "- ", one dash and one space',
        ),
        (refused(unreadable=True), UNREADABLE),
    ],
)
def test_each_cause_has_its_own_wording(item, reason):
    assert refusal_lines([("system/nemawashi/a.md", item)]) == [
        f"system/nemawashi/a.md:4: {reason}"
    ]


def test_several_causes_join_with_semicolons():
    item = refused(Malformation.NOTHING_AFTER_BOX, Malformation.OTHER_MARKER, unreadable=True)

    assert refusal_lines([("a.md", item)]) == [
        "a.md:4: nothing follows the box; "
        'the box follows a marker other than "- ", one dash and one space; ' + UNREADABLE
    ]


def test_seeds_sort_by_path_bytes_and_items_by_line():
    item = Malformation.NO_NAME
    given = [
        ("é.md", refused(item, line=1)),
        ("a.md", refused(item, line=10)),
        ("Z.md", refused(item, line=1)),
        ("a.md", refused(item, line=9)),
    ]

    assert [line.rsplit(": ", 1)[0] for line in refusal_lines(given)] == [
        "Z.md:1", "a.md:9", "a.md:10", "é.md:1",
    ]


@pytest.mark.parametrize(
    ("path", "box", "written_path", "written_box"),
    [
        ("a\x1bb.md", "X", "a\\x1bb.md", "X"),
        ("a.md", "\t", "a.md", "\\x09"),
        ("a.md", "\x7f", "a.md", "\\x7f"),
        ("a\nb.md", "X", "a\\x0ab.md", "X"),
    ],
)
def test_control_characters_in_a_path_or_box_are_written_as_hex(
    path, box, written_path, written_box
):
    (line,) = refusal_lines([(path, refused(Malformation.UNKNOWN_BOX, box=box))])

    assert line.startswith(f"{written_path}:4: the box is [{written_box}], ")
    assert "\n" not in line


def test_printable_leaves_every_other_character_as_it_is():
    assert printable("é $'\" \x1f") == "é $'\" \\x1f"


def test_a_path_starting_with_a_dash_is_written_as_is():
    (line,) = refusal_lines([("-x.md", refused(Malformation.NO_NAME))])

    assert line == "-x.md:4: no name stands before the dash"


def test_nothing_refused_gives_no_line():
    assert refusal_lines([]) == []

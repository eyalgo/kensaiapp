"""The line grammar of a satellites roster."""

from __future__ import annotations

from kensai.domain.satellite_roster import RosterRow, roster_rows


def test_each_row_takes_the_kind_of_the_section_it_sits_in():
    text = (
        "## Consumers\n\n| name | path |\n|---|---|\n| `one` | /a |\n| `two` | /b |\n\n"
        "## Producers\n\n| `three` | /c |\n"
    )

    assert roster_rows(text) == [
        RosterRow("one", "/a", "consumer"),
        RosterRow("two", "/b", "consumer"),
        RosterRow("three", "/c", "producer"),
    ]


def test_a_table_outside_both_sections_gives_no_row():
    text = (
        "| `early` | /a |\n## Consumers\n| `kept` | /b |\n## The two kinds\n| `late` | /c |\n"
    )

    assert roster_rows(text) == [RosterRow("kept", "/b", "consumer")]


def test_a_row_whose_name_is_not_backticked_is_not_read():
    assert roster_rows("## Consumers\n| consumer | /a |\n") == []


def test_a_path_is_given_stripped_with_its_tilde_left_in_place():
    text = "## Consumers\n| `bare` |   ~/work/a   |\n| `ticked` | `~/work/b` |\n"

    assert [row.path_text for row in roster_rows(text)] == ["~/work/a", "~/work/b"]


def test_a_text_with_no_roster_gives_no_rows():
    assert roster_rows("") == []
    assert roster_rows("# Satellites\n\nNone yet.\n") == []

"""Tests of how the rows of the language registry's table are read."""

from __future__ import annotations

from kensai.domain.language_registry import (
    PacketRow,
    registry_extensions,
    registry_rows,
    row_for,
)

REGISTRY_TEXT = (
    "## The language registry\n\n"
    "| Language | Folder | File extensions |\n"
    "|---|---|---|\n"
    "| JavaScript | javascript | `.js`, `.mjs`, `.cjs` |\n"
    "| Python | python | `.py` |\n"
    "| TypeScript | typescript | `.ts`, `.tsx`, `.mts`, `.cts` |\n\n"
    "## The seven concerns\n\n"
    "| Concern | File | Notes |\n|---|---|---|\n| Toolchain | `toolchain.md` | `.md` |\n"
)
ROWS = (
    PacketRow("JavaScript", "javascript", (".js", ".mjs", ".cjs")),
    PacketRow("Python", "python", (".py",)),
    PacketRow("TypeScript", "typescript", (".ts", ".tsx", ".mts", ".cts")),
)


def test_registry_extensions_maps_each_extension_to_its_folder() -> None:
    extensions = registry_extensions(REGISTRY_TEXT)

    assert extensions[".py"] == "python" and extensions[".tsx"] == "typescript"
    assert ".md" not in extensions  # the second table's rows are not registry rows


def test_registry_rows_keep_name_folder_and_extensions_in_table_order() -> None:
    assert registry_rows(REGISTRY_TEXT) == ROWS


def test_registry_rows_do_not_read_the_concern_table() -> None:
    assert [row.language for row in registry_rows(REGISTRY_TEXT)] == [
        "JavaScript", "Python", "TypeScript",
    ]


def test_a_text_with_no_table_gives_no_rows() -> None:
    assert registry_rows("## The language registry\n\nNo table here.\n") == ()
    assert registry_rows("") == ()


def test_row_for_matches_in_any_letter_case() -> None:
    assert row_for(ROWS, "pYTHON") == ROWS[1]
    assert row_for(ROWS, "typescript") == ROWS[2]


def test_row_for_an_unknown_name_gives_nothing() -> None:
    assert row_for(ROWS, "Kotlin") is None
    assert row_for((), "Python") is None

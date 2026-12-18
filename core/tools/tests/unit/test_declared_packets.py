"""Tests of the pick: which packets a card's `Languages:` line names."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, create_autospec

import pytest
from kensai.domain.declared_packets import (
    DeclaredPacket,
    Pick,
    declared_languages,
    pick_packets,
)

REGISTRY_TEXT = (
    "## The language registry\n\n"
    "| Language | Folder | File extensions |\n"
    "|---|---|---|\n"
    "| JavaScript | javascript | `.js` |\n"
    "| Python | python | `.py` |\n"
    "| Shell | shell | `.sh` |\n"
)
PYTHON_README = "doctrine/engineering/languages/python/README.md"
JAVASCRIPT_README = "doctrine/engineering/languages/javascript/README.md"
SHELL_README = "doctrine/engineering/languages/shell/README.md"


def files(*present: str) -> MagicMock:
    mock = create_autospec(os.path.isfile)
    mock.side_effect = lambda path: path in present
    return mock


def card(value: str) -> str:
    return f"# Project\n\n**Product path:** app\n**Languages:** {value}\n"


def test_python_alone_picks_no_javascript_packet() -> None:
    has_file = files(PYTHON_README, JAVASCRIPT_README)

    pick = pick_packets(declared_languages(card("Python")), REGISTRY_TEXT, has_file=has_file)

    assert pick == Pick((DeclaredPacket("Python", PYTHON_README),), registry_read=True)
    has_file.assert_called_once_with(PYTHON_README)


@pytest.mark.parametrize(
    "value, expected",
    [
        pytest.param(
            "Python, JavaScript",
            (("Python", PYTHON_README), ("JavaScript", JAVASCRIPT_README)),
            id="card-order",
        ),
        pytest.param(
            "shell, python",
            (("Shell", SHELL_README), ("Python", PYTHON_README)),
            id="registry-spelling",
        ),
    ],
)
def test_both_declared_languages_are_picked_in_card_order(
    value: str, expected: tuple[tuple[str, str], ...]
) -> None:
    has_file = files(PYTHON_README, JAVASCRIPT_README, SHELL_README)

    pick = pick_packets(declared_languages(card(value)), REGISTRY_TEXT, has_file=has_file)

    assert pick.packets == tuple(DeclaredPacket(*packet) for packet in expected)


def test_a_repeat_in_another_letter_case_counts_once() -> None:
    assert declared_languages(card("Python, PYTHON, python")) == ("Python",)


def test_a_comment_and_empty_entries_name_no_language() -> None:
    value = "Python, Python, <!-- a note naming Rust -->"

    assert declared_languages(card(value)) == ("Python",)


def test_the_first_languages_line_counts() -> None:
    text = "**Languages:** Python\n**Languages:** Rust\n"

    assert declared_languages(text) == ("Python",)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("# Project\n\n**Product path:** app\n", id="no-line"),
        pytest.param(card(""), id="empty"),
        pytest.param(card(" , ,"), id="no-entry"),
        pytest.param(card("<blank>"), id="placeholder"),
        pytest.param(card("<blank>   <!-- a note, with commas -->"), id="placeholder-comment"),
        pytest.param(card("none"), id="none"),
        pytest.param(card("NONE  <!-- prose product -->"), id="none-upper"),
        pytest.param(None, id="unreadable"),
    ],
)
def test_a_card_with_no_languages_line_declares_nothing(text: str | None) -> None:
    assert declared_languages(text) == ()


def test_a_language_with_no_row_has_no_packet() -> None:
    pick = pick_packets(("Kotlin", "Python"), REGISTRY_TEXT, has_file=files(PYTHON_README))

    assert pick.packets == (
        DeclaredPacket("Kotlin", None), DeclaredPacket("Python", PYTHON_README),
    )
    assert pick.registry_read


def test_a_registered_language_with_no_readme_has_no_packet() -> None:
    has_file = files()

    pick = pick_packets(("python",), REGISTRY_TEXT, has_file=has_file)

    assert pick.packets == (DeclaredPacket("Python", None),)
    has_file.assert_called_once_with(PYTHON_README)


def test_an_unreadable_registry_claims_nothing_about_a_packet() -> None:
    has_file = files(PYTHON_README)

    pick = pick_packets(("python", "Kotlin"), None, has_file=has_file)

    assert pick == Pick(
        (DeclaredPacket("python", None), DeclaredPacket("Kotlin", None)), registry_read=False
    )
    has_file.assert_not_called()


def test_a_registry_with_no_rows_counts_as_unreadable() -> None:
    has_file = files(PYTHON_README)

    pick = pick_packets(("Python",), "## The language registry\n", has_file=has_file)

    assert pick == Pick((DeclaredPacket("Python", None),), registry_read=False)
    has_file.assert_not_called()

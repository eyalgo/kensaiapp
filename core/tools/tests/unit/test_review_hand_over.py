"""Tests of the language hand-over that stands before the review prompt."""

from __future__ import annotations

from kensai.domain.declared_packets import DeclaredPacket, Pick
from kensai.domain.review_hand_over import above_prompt, picked_packets, saved_lines

SAVED_HEADING = (
    "==> A saved review result counts — take its language lines below and open no language "
    "packet <==\n"
).encode()
PICK_HEADING = (
    "==> No saved review result counts — take the languages below, which the project card "
    "declares <==\n"
).encode()
PROMPT_HEADING = b"==> Review prompt <==\n"
PYTHON = DeclaredPacket("Python", "doctrine/engineering/languages/python/README.md")


def test_each_hand_over_has_its_own_heading() -> None:
    pick = Pick((PYTHON,), registry_read=True)

    assert saved_lines(b"Language resolution:\n- x\n").startswith(SAVED_HEADING)
    assert picked_packets(pick, "/host/core").startswith(PICK_HEADING)
    assert above_prompt(b"x\n", b"prompt") == b"x\n" + PROMPT_HEADING + b"prompt"


def test_the_saved_block_is_whole_and_a_missing_line_ending_is_added() -> None:
    block = b"Language resolution:\r\n- a \xff\n\n- b\n"

    assert saved_lines(block) == SAVED_HEADING + block
    assert saved_lines(block[:-1]) == SAVED_HEADING + block


def test_the_prompts_bytes_end_the_output_in_one_piece() -> None:
    prompt = b"# review\r\n\xff no line ending"

    output = above_prompt(saved_lines(b"Language resolution:\n- x\n"), prompt)

    assert output.endswith(PROMPT_HEADING + prompt)
    assert output.count(prompt) == 1


def test_no_hand_over_leaves_the_prompt_alone() -> None:
    assert above_prompt(b"", b"prompt\xff") == b"prompt\xff"


def test_the_pick_gives_each_language_its_absolute_readme_or_says_it_has_no_packet() -> None:
    pick = Pick((PYTHON, DeclaredPacket("Kotlin", None)), registry_read=True)

    assert picked_packets(pick, "/host/core") == PICK_HEADING + (
        "- Python — open its packet at "
        "/host/core/doctrine/engineering/languages/python/README.md\n"
        "- Kotlin — no packet for this language, so proceed on the language-agnostic floor\n"
    ).encode()


def test_an_unreadable_registry_names_no_language_as_packet_less() -> None:
    pick = Pick(
        (DeclaredPacket("python", None), DeclaredPacket("Kotlin", None)), registry_read=False
    )

    assert picked_packets(pick, "/host/core") == PICK_HEADING + (
        "The language registry's table could not be read in "
        "/host/core/doctrine/engineering/languages/README.md, so no packet was looked up for the "
        "languages below. Look for each language's packet yourself, in the folders beside that "
        "file.\n- python\n- Kotlin\n"
    ).encode()

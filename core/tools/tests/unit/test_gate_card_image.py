"""The `Gate image:` line of a project card: what names a container, none, or a refusal."""

from __future__ import annotations

import pytest

from kensai.domain.gate_environment_decision import (
    CardImage,
    CardImageFault,
    InvalidCardImage,
    read_card_image,
)


def card(*values: str) -> str:
    lines = [f"**Gate image:** {value}" for value in values]
    return "\n".join(["# Project", "**Test command:** pytest", *lines, ""])


def test_tagged_card_image_names_one_container():
    assert read_card_image(card("localhost/kensai-tools-gate:1")) == CardImage(
        "localhost/kensai-tools-gate", "1")


def test_registry_port_is_not_the_image_tag():
    assert read_card_image(card("registry.example:5000/team/gate:7")) == CardImage(
        "registry.example:5000/team/gate", "7")


@pytest.mark.parametrize("value", [
    "`localhost/gate:1`",
    "   localhost/gate:1   ",
    "localhost/gate:1          <!-- the gate image -->",
    "`localhost/gate:1` <!-- the gate image -->",
    "localhost/gate:1 <!-- an unclosed comment",
])
def test_card_markup_and_comment_leave_the_reference_intact(value):
    assert read_card_image(card(value)) == CardImage("localhost/gate", "1")


@pytest.mark.parametrize("text", [
    card(), card(""), card("none"), card("None"), card("NONE"), card("`none`"),
    card("none <!-- optional; `none`, or one image -->"), card("``"),
])
def test_absent_empty_and_none_name_no_image(text):
    assert read_card_image(text) is None


@pytest.mark.parametrize("value, fault, shown, tag", [
    ("localhost/gate", CardImageFault.NO_TAG, "localhost/gate", None),
    ("registry.example.com:5000/app", CardImageFault.NO_TAG,
     "registry.example.com:5000/app", None),
    ("localhost/gate:", CardImageFault.NO_TAG, "localhost/gate:", None),
    (":1", CardImageFault.NO_IMAGE, ":1", None),
    ("localhost/gate:latest", CardImageFault.LATEST, "localhost/gate:latest", "latest"),
    ("localhost/gate:LaTeSt", CardImageFault.LATEST, "localhost/gate:LaTeSt", "LaTeSt"),
    ("localhost/gate@sha256:abc123", CardImageFault.DIGEST,
     "localhost/gate@sha256:abc123", None),
    ("localhost/gate :1", CardImageFault.WHITESPACE, "localhost/gate :1", None),
    ("localhost/gate:1\tlocalhost/other:2", CardImageFault.WHITESPACE,
     "localhost/gate:1\tlocalhost/other:2", None),
])
def test_invalid_image_is_never_an_absent_choice(value, fault, shown, tag):
    assert read_card_image(card(value)) == InvalidCardImage(fault, shown, tag)


@pytest.mark.parametrize("values", [
    ("localhost/gate:1", "localhost/gate:1"),
    ("localhost/gate:1", "localhost/gate:2"),
    ("none", "localhost/gate:1"),
    ("localhost/gate:1", ""),
])
def test_repeated_gate_image_fields_are_invalid(values):
    found = read_card_image(card(*values))
    assert isinstance(found, InvalidCardImage)
    assert found.fault is CardImageFault.REPEATED


@pytest.mark.parametrize("opening, closing", [
    ("```", "```"),
    ("~~~", "~~~"),
    ("```markdown", "````"),
    ("````", "```\n**Gate image:** localhost/still-inside:1\n````"),
    ("```", "~~~\n**Gate image:** localhost/still-inside:1\n```"),
    ("```", "```python\n**Gate image:** localhost/still-inside:1\n```"),
])
def test_example_in_a_fenced_block_is_not_a_card_field(opening, closing):
    example = f"{opening}\n**Gate image:** localhost/example:9\n{closing}\n"
    assert read_card_image(card() + example) is None
    assert read_card_image(example + card("localhost/gate:1")) == CardImage("localhost/gate", "1")


@pytest.mark.parametrize("invalid, message", [
    (InvalidCardImage(CardImageFault.REPEATED, "", None),
     "project demo has more than one `Gate image:` line on its card, and the card names one gate "
     "image at most"),
    (InvalidCardImage(CardImageFault.NO_TAG, "localhost/gate", None),
     "the `Gate image:` line on the card of project demo names localhost/gate, which has no tag, "
     "and the gate needs an explicit tag"),
    (InvalidCardImage(CardImageFault.NO_IMAGE, ":1", None),
     "the `Gate image:` line on the card of project demo names :1, and the gate needs an image "
     "with a tag"),
    (InvalidCardImage(CardImageFault.LATEST, "localhost/gate:Latest", "Latest"),
     "the `Gate image:` line on the card of project demo names localhost/gate:Latest, whose tag "
     "is Latest, and the gate needs a tag other than latest"),
    (InvalidCardImage(CardImageFault.DIGEST, "gate@sha256:ab", None),
     "the `Gate image:` line on the card of project demo names gate@sha256:ab, which is a digest, "
     "and the gate needs an image with a tag"),
    (InvalidCardImage(CardImageFault.WHITESPACE, "gate :1", None),
     "the `Gate image:` line on the card of project demo holds whitespace inside \"gate :1\", and "
     "the line names one image with its tag"),
])
def test_each_fault_is_named_for_the_person_who_fixes_the_card(invalid, message):
    assert invalid.message("demo") == message

"""Tests of how the container image is found in a packet's environment text."""

from __future__ import annotations

import pytest
from kensai.domain.packet_image import PacketImage, packet_image

ANCHOR = "Start a container from the official image, `docker.io/library/python`, tagged with"
WRAPPED = (
    "# Gate environment\n\n## Provisioning\n\n"
    "Python's gates run here. " + ANCHOR + "\n"
    "CI's version. Nothing else is installed.\n\n"
    "## In the macOS guest\n\nx\n"
)


def test_packet_image_finds_the_image_its_line_and_its_sentence() -> None:
    assert packet_image(WRAPPED) == PacketImage(
        image="docker.io/library/python",
        anchor="Python's gates run here. " + ANCHOR,
        stated_in=ANCHOR + " CI's version.",
    )


def test_an_image_in_a_list_item_is_found() -> None:
    text = (
        "## Provisioning\n\n- **In the guest:** nothing is installed.\n"
        "- **In a container:** start one from\n  `docker.io/library/rust`, at its toolchain.\n"
        "- **Later:** more.\n"
    )

    assert packet_image(text) == PacketImage(
        image="docker.io/library/rust",
        anchor="  `docker.io/library/rust`, at its toolchain.",
        stated_in="**In a container:** start one from `docker.io/library/rust`, at its toolchain.",
    )


def test_an_image_named_in_another_section_is_not_taken() -> None:
    text = (
        "## Default\n\nUse `docker.io/library/ubuntu`.\n\n## Provisioning\n\nNone.\n\n"
        "## Later\n\nUse `docker.io/library/node`.\n"
    )

    assert packet_image(text) is None


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("## Provisioning\n\nNo container default.\n", id="no-image"),
        pytest.param("## Provisioning\n\nThe `ubuntu` image.\n", id="not-docker-io"),
    ],
)
def test_a_text_that_names_no_image_gives_nothing(text: str) -> None:
    assert packet_image(text) is None

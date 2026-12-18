"""The container image a language packet's gate-environment text names.

WHY THIS EXISTS: a run that writes the gate's inputs needs each packet's image, and a later run
opens no packet file. A program reads the line and hands it on.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

_SECTION = "## Provisioning"
_IMAGE = re.compile(r"`(docker\.io/[^`\s]+)`")
_LIST_MARKER = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
# A full stop inside a quotation or parenthesis ends a sentence too; a lower-case next word
# (`e.g. this`) does not.
_SENTENCE_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][)\"*]))\s+(?=[A-Z`*(\"\[])")


@dataclass(frozen=True)
class PacketImage:
    """`anchor` is the file's own line naming the image; `stated_in` is the whole sentence that
    names it, on one line, because a packet may name its image under a condition."""

    image: str
    anchor: str
    stated_in: str


def packet_image(environment_text: str) -> PacketImage | None:
    """The first image the text's `## Provisioning` section names, or `None`."""
    for paragraph in _paragraphs(environment_text):
        for line in paragraph:
            found = _IMAGE.search(line)
            if found:
                return PacketImage(found[1], line, _sentence_naming(found[0], paragraph))
    return None


def _paragraphs(environment_text: str) -> Iterator[list[str]]:
    """The section's paragraphs, each as its own lines. A list item starts a new one."""
    paragraph: list[str] = []
    in_section = False
    for line in environment_text.splitlines():
        if line.startswith("## "):
            in_section = line.strip() == _SECTION
        if not in_section or line.startswith("#") or not line.strip() or _LIST_MARKER.match(line):
            if paragraph:
                yield paragraph
            paragraph = []
        if in_section and line.strip() and not line.startswith("#"):
            paragraph.append(line)
    if paragraph:
        yield paragraph


def _sentence_naming(quoted_image: str, paragraph: list[str]) -> str:
    joined = " ".join(line.strip() for line in paragraph)
    sentences = _SENTENCE_END.split(_LIST_MARKER.sub("", joined))
    return next(sentence for sentence in sentences if quoted_image in sentence)

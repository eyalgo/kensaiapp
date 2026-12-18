"""How a product names the environment its gates run in, read from the text it is written in.

The decision entry is the `docs/nfdr.md` § 8 grammar; the card's choice is its `Gate image:` line.
Everything here takes text and returns a value; who acquired the text, and what it outranks, is
the gate's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from kensai.domain.gate_environment_types import Architecture, OverrideKind

__version__ = "1.0.0"


@dataclass(frozen=True)
class RecordDecision:
    """The environment an entry in the record names, and the entry's own text as its quote."""

    environment: OverrideKind
    image: str | None
    tag: str | None
    architecture: Architecture | None
    quote: str


@dataclass(frozen=True)
class RecordConflict:
    """The record's entries differ: none of them is the decision."""


class CardImageFault(Enum):
    """Why a card's `Gate image:` line names no container it can be taken for."""

    REPEATED = "repeated"
    NO_TAG = "no tag"
    NO_IMAGE = "no image"
    LATEST = "latest"
    DIGEST = "digest"
    WHITESPACE = "whitespace"


@dataclass(frozen=True)
class CardImage:
    """The one container a card names."""

    image: str
    tag: str


@dataclass(frozen=True)
class InvalidCardImage:
    """A filled `Gate image:` line that is refused: never the same as a card that names none.
    `value` is the line's value as read, and `tag` is set only for the fault that names it."""

    fault: CardImageFault
    value: str
    tag: str | None

    def message(self, project: str) -> str:
        """What the person who fixes the card of `project` is told."""
        if self.fault is CardImageFault.REPEATED:
            return (f"project {project} has more than one `Gate image:` line on its card, and the "
                    "card names one gate image at most")
        line = f"the `Gate image:` line on the card of project {project}"
        if self.fault is CardImageFault.WHITESPACE:
            return (f'{line} holds whitespace inside "{self.value}", and the line names one image '
                    "with its tag")
        ending = {
            CardImageFault.NO_TAG: "which has no tag, and the gate needs an explicit tag",
            CardImageFault.NO_IMAGE: "and the gate needs an image with a tag",
            CardImageFault.LATEST: (f"whose tag is {self.tag}, and the gate needs a tag other than "
                                    "latest"),
            CardImageFault.DIGEST: "which is a digest, and the gate needs an image with a tag",
        }[self.fault]
        return f"{line} names {self.value}, {ending}"


_CARD_IMAGE_LINE = re.compile(r"^\s*\**Gate image:\**(.*)$")
CARD_COMMENT = re.compile(r"\s*<!--.*?(?:-->|$)")
_CARD_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def card_value(raw: str) -> str:
    """A card line's value without its trailing comment and one enclosing pair of backticks."""
    value = CARD_COMMENT.sub("", raw).strip()
    if len(value) > 1 and value.startswith("`") and value.endswith("`") and "`" not in value[1:-1]:
        value = value[1:-1].strip()
    return value


def _card_image_values(card_text: str) -> list[str]:
    """The value of every `Gate image:` line outside a fenced block, without its comment and one
    enclosing pair of backticks. A fence is closed only by its own marker, at least as long, with
    nothing after it."""
    values: list[str] = []
    fence = ""
    for line in card_text.splitlines():
        marker = _CARD_FENCE.match(line)
        if fence:
            if marker and marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = ""
            continue
        if marker:
            fence = marker.group(1)
            continue
        found = _CARD_IMAGE_LINE.match(line)
        if found:
            values.append(card_value(found.group(1)))
    return values


def read_card_image(card_text: str) -> CardImage | InvalidCardImage | None:
    """The container the card's `Gate image:` line names. `None` is no line, an empty value or
    `none` in any case. The tag follows the last colon after the last `/`, so a registry's port is
    part of the image."""
    values = _card_image_values(card_text)
    if len(values) > 1:
        return InvalidCardImage(CardImageFault.REPEATED, "", None)
    if not values or values[0].lower() in ("", "none"):
        return None
    value = values[0]
    if any(character.isspace() for character in value):
        return InvalidCardImage(CardImageFault.WHITESPACE, value, None)
    if "@" in value:
        return InvalidCardImage(CardImageFault.DIGEST, value, None)
    colon = value.rfind(":")
    if colon <= value.rfind("/") or colon == len(value) - 1:
        return InvalidCardImage(CardImageFault.NO_TAG, value, None)
    image, tag = value[:colon], value[colon + 1:]
    if not image:
        return InvalidCardImage(CardImageFault.NO_IMAGE, value, None)
    if tag.lower() == "latest":
        return InvalidCardImage(CardImageFault.LATEST, value, tag)
    return CardImage(image, tag)


_FIELD_SPAN = re.compile(r"`([^`\n]+)`")
_FIELD = re.compile(r"^(environment|image|tag|architecture):\s*(\S.*)$")
_HEADING_LINE = re.compile(r"^(#{1,6})\s+(\S.*)$")
_SECTION_EIGHT = re.compile(r"^8\.?(?:\s.*)?$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_ENVIRONMENTS = {kind.value for kind in OverrideKind}
_ARCHITECTURES = {architecture.value for architecture in Architecture}


def _section_eight_items(text: str) -> list[str]:
    """Every list item of the section whose heading is numbered 8, each as its own lines (wrapped
    lines and subsections included), joined as the file holds them. The section runs to the next
    heading of the same level or a higher one. A fenced block is skipped whole."""
    items: list[str] = []
    current: list[str] | None = None
    in_section, level, fence = False, 0, None

    def close() -> None:
        nonlocal current
        if current:
            items.append("\n".join(current).rstrip())
        current = None

    for line in text.split("\n"):
        opening = _FENCE.match(line)
        if fence is not None:
            if opening and opening.group(1)[0] == fence:
                fence = None
            continue
        if opening:
            close()
            fence = opening.group(1)[0]
            continue
        heading = _HEADING_LINE.match(line)
        if heading:
            close()
            if in_section and len(heading.group(1)) <= level:
                in_section = False
            if not in_section and _SECTION_EIGHT.match(heading.group(2).strip()):
                in_section, level = True, len(heading.group(1))
            continue
        if not in_section:
            continue
        if _LIST_ITEM.match(line):
            close()
            current = [line]
        elif current is not None:
            if line.strip() and not line[:1].isspace() and not current[-1].strip():
                close()
            else:
                current.append(line)
    close()
    return items


def _entry_fields(item: str) -> dict[str, list[str]] | None:
    """The distinct values each field of the item's inline-code spans gives, in order, or `None`
    when the item names no environment this tool knows."""
    given: dict[str, list[str]] = {}
    for span in _FIELD_SPAN.findall(item):
        found = _FIELD.match(span.strip())
        if not found:
            continue
        name, value = found.group(1), found.group(2).strip()
        if (name == "environment" and value not in _ENVIRONMENTS) \
                or (name == "architecture" and value not in _ARCHITECTURES):
            continue
        if value not in given.setdefault(name, []):
            given[name].append(value)
    return given if "environment" in given else None


def read_current_decision(text: str | None) -> RecordDecision | RecordConflict | None:
    """The environment decision the record's § 8 makes. Entries are compared by what each supplies
    (environment, image, tag, architecture), before any default: equal tuples are one decision,
    and any difference — across entries or inside one — picks none. `None` is no entry at all,
    which is also what an absent file gives."""
    if text is None:
        return None
    entries: list[tuple[tuple, str]] = []
    for item in _section_eight_items(text):
        given = _entry_fields(item)
        if given is None:
            continue
        if any(len(values) > 1 for values in given.values()):
            return RecordConflict()
        entries.append((tuple((given.get(name) or [None])[0]
                              for name in ("environment", "image", "tag", "architecture")), item))
    if not entries:
        return None
    if len({fields for fields, _item in entries}) > 1:
        return RecordConflict()
    (environment, image, tag, architecture), quote = entries[0]
    return RecordDecision(OverrideKind(environment), image, tag,
                          Architecture(architecture) if architecture else None, quote)

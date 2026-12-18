"""The language hand-over that stands before a developer run's review prompt.

WHY THIS EXISTS: a developer run was left to find its own language rules, and one that took a saved
review result read the packets again. The program that hands the review prompt hands the rules with
it. They stand before the prompt, because a run's tool may cut a long output and keep its head, and
the rules must not be what is lost.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from kensai.domain.declared_packets import DeclaredPacket, Pick
from kensai.domain.language_registry import REGISTRY_FILE

_SAVED_HEADING = (
    "==> A saved review result counts — take its language lines below and open no language "
    "packet <=="
)
_PICK_HEADING = (
    "==> No saved review result counts — take the languages below, which the project card "
    "declares <=="
)
_PROMPT_HEADING = "==> Review prompt <=="
_HAS_PACKET = "- {language} — open its packet at {packet}"
_HAS_NO_PACKET = (
    "- {language} — no packet for this language, so proceed on the language-agnostic floor"
)
_NO_REGISTRY = (
    "The language registry's table could not be read in {registry}, so no packet was looked up "
    "for the languages below. Look for each language's packet yourself, in the folders beside "
    "that file."
)
_LANGUAGE_ALONE = "- {language}"


def saved_lines(block: bytes) -> bytes:
    """A saved result's language block under its heading, its bytes unchanged."""
    ending = b"" if block.endswith((b"\n", b"\r")) else b"\n"
    return _line(_SAVED_HEADING) + block + ending


def picked_packets(pick: Pick, core_root: str) -> bytes:
    """The declared languages under their heading, each with its packet's absolute path under
    `core_root`. An unread registry claims nothing about any packet."""
    lines = [_PICK_HEADING]
    if not pick.registry_read:
        lines.append(_NO_REGISTRY.format(registry=PurePosixPath(core_root, REGISTRY_FILE)))
        lines += [_LANGUAGE_ALONE.format(language=packet.language) for packet in pick.packets]
    else:
        lines += [_packet_line(packet, core_root) for packet in pick.packets]
    return b"".join(_line(line) for line in lines)


def above_prompt(hand_over: bytes, prompt: bytes) -> bytes:
    """The whole output: the prompt alone, or the hand-over and then the prompt under its own
    heading. The prompt's bytes end it, unchanged."""
    if not hand_over:
        return prompt
    return hand_over + _line(_PROMPT_HEADING) + prompt


def _packet_line(packet: DeclaredPacket, core_root: str) -> str:
    if packet.readme is None:
        return _HAS_NO_PACKET.format(language=packet.language)
    path = PurePosixPath(core_root, packet.readme)
    return _HAS_PACKET.format(language=packet.language, packet=path)


def _line(text: str) -> bytes:
    return f"{text}\n".encode()

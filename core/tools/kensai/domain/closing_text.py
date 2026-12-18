"""Which of the closing commit's text a phase's prompt output holds.

WHY THIS EXISTS: the closing commit's form used to sit whole in the skill's `SKILL.md`, which a
developer run reads before any phase prompt, so a run held every piece of it from its first call.
The form now stands once in `prompts/closing_commit.md`, and each piece names the phases it is
handed to. This module reads that marked source and decides which of its text a phase prints.

Bytes in, bytes out: only the matching of a line decodes it, so a line ending and a byte that is not
valid UTF-8 pass through as they stand. A marker is matched as a whole stripped line, inside a
fenced block as well as outside, because the record's pieces are marked within its fence.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

from dataclasses import dataclass

from kensai.domain.phase_prompts import Phase

__version__ = "1.0.0"

SLOT_LINE = "<!-- closing commit text -->"
_COMMENT_OPEN = "<!--"
_COMMENT_CLOSE = "-->"
_HAND_TO = "hand to:"
_KEPT = "kept in SKILL.md:"


@dataclass(frozen=True)
class Text:
    """A piece of the marked source that a phase prints as it stands."""

    data: bytes


@dataclass(frozen=True)
class Kept:
    """A piece that stays written in `SKILL.md`, named by its comment pair there."""

    name: str


def _stripped(line: bytes) -> str:
    return line.decode("utf-8", errors="replace").strip()


def has_slot(prompt: bytes) -> bool:
    """Whether the prompt holds the slot line alone on a line."""
    return any(_stripped(line) == SLOT_LINE for line in prompt.splitlines(keepends=True))


def filled(prompt: bytes, text: bytes) -> bytes:
    """The prompt with each slot line, its ending included, replaced by `text`."""
    return b"".join(
        text if _stripped(line) == SLOT_LINE else line
        for line in prompt.splitlines(keepends=True)
    )


def kept_piece(skill_md: bytes, name: str) -> bytes | None:
    """The bytes between a kept piece's two comment lines, or None unless the pair stands once."""
    opening, closing = f"<!-- closing text: {name} -->", f"<!-- end closing text: {name} -->"
    lines = skill_md.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if _stripped(line) == opening]
    ends = [i for i, line in enumerate(lines) if _stripped(line) == closing]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        return None
    return b"".join(lines[starts[0] + 1 : ends[0]])


def _marker(stripped: str) -> tuple[list[str], str | None] | None:
    """The phase names and kept name a `hand to` line carries, or None when it is no such line.

    A `;` with no kept name after it is no such line: the name was cut, and the piece with it."""
    if not (stripped.startswith(_COMMENT_OPEN) and stripped.endswith(_COMMENT_CLOSE)):
        return None
    inner = stripped[len(_COMMENT_OPEN) : -len(_COMMENT_CLOSE)].strip()
    if not inner.startswith(_HAND_TO):
        return None
    phases_part, semicolon, kept_part = inner[len(_HAND_TO) :].partition(";")
    names = [name.strip() for name in phases_part.split(",")]
    if not semicolon:
        return names, None
    kept_part = kept_part.strip()
    kept_name = kept_part[len(_KEPT) :].strip()
    if not kept_part.startswith(_KEPT) or not kept_name:
        return None
    return names, kept_name


def parts_for(source: bytes, phase: Phase) -> list[Text | Kept] | None:
    """The phase's parts in file order, or None when the source cannot be read as marked text."""
    pieces: list[tuple[set[Phase], str | None, list[bytes]]] = []
    for line in source.splitlines(keepends=True):
        stripped = _stripped(line)
        marker = _marker(stripped)
        if marker is not None:
            try:
                named = {Phase(name) for name in marker[0]}
            except ValueError:
                return None
            pieces.append((named, marker[1], []))
        elif pieces and stripped.startswith(_COMMENT_OPEN) and stripped.endswith(_COMMENT_CLOSE):
            return None
        elif pieces:
            pieces[-1][2].append(line)
    parts: list[Text | Kept] = []
    for named, kept, lines in pieces:
        if kept is not None and any(_stripped(line) for line in lines):
            return None
        if phase not in named:
            continue
        if kept is not None:
            parts.append(Kept(kept))
        elif lines:
            parts.append(Text(b"".join(lines)))
    return parts or None

"""Which language packets a project card's `Languages:` line names.

WHY THIS EXISTS: a developer run that made no review yet was left to read the card, the registry and
the packet folders itself. The pick is made by a program, so a run is handed only the packets of the
languages its card declares.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from kensai.domain.labelled_line import labelled_value
from kensai.domain.language_registry import PACKET_ROOT, registry_rows, row_for

_LABEL = "**Languages:**"
_COMMENT_OPEN = "<!--"
_NO_LANGUAGE = "none"


@dataclass(frozen=True)
class DeclaredPacket:
    """One declared language. `readme` is relative to `<CORE>`, `None` when no packet was found."""

    language: str
    readme: str | None


@dataclass(frozen=True)
class Pick:
    """The declared languages' packets, in the card's order. Where `registry_read` is false, no
    `readme` says anything about whether a packet exists."""

    packets: tuple[DeclaredPacket, ...]
    registry_read: bool


def declared_languages(card_text: str | None) -> tuple[str, ...]:
    """The languages the card's first `Languages:` line declares, each once, spelled as first
    written. Empty when the card is unreadable or its line declares none."""
    value = labelled_value((card_text or "").splitlines(), _LABEL) or ""
    value = value.split(_COMMENT_OPEN, 1)[0].strip()
    is_placeholder = value.startswith("<") and value.endswith(">")
    if is_placeholder or value.casefold() == _NO_LANGUAGE:
        return ()
    names: dict[str, str] = {}
    for entry in value.split(","):
        name = entry.strip()
        if name:
            names.setdefault(name.casefold(), name)
    return tuple(names.values())


def pick_packets(
    languages: Sequence[str], registry_text: str | None, *, has_file: Callable[[str], bool]
) -> Pick:
    """Match each language to its packet's `README.md`. `has_file` takes a `<CORE>`-relative
    path."""
    rows = registry_rows(registry_text or "")
    if not rows:
        return Pick(tuple(DeclaredPacket(name, None) for name in languages), registry_read=False)
    packets = []
    for name in languages:
        row = row_for(rows, name)
        if row is None:
            packets.append(DeclaredPacket(name, None))
            continue
        readme = str(PACKET_ROOT / row.folder / "README.md")
        packets.append(DeclaredPacket(row.language, readme if has_file(readme) else None))
    return Pick(tuple(packets), registry_read=True)

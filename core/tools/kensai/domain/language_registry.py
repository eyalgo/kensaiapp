"""The language registry's table: which language has which packet folder and file extensions.

WHY THIS EXISTS: the gate tool and the phase prompt program both ask which packet a language has,
and one parser gives them one answer. The table is the one `languages/README.md` holds under its
registry heading; the concern table below it has the same row shape and is not read.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

# Both are relative to `<CORE>`.
PACKET_ROOT = PurePosixPath("doctrine", "engineering", "languages")
REGISTRY_FILE = PACKET_ROOT / "README.md"


@dataclass(frozen=True)
class PacketRow:
    """One row of the registry table."""

    language: str
    folder: str
    extensions: tuple[str, ...]


def registry_rows(readme_text: str) -> tuple[PacketRow, ...]:
    """The registry table's rows, in table order. Empty when the text holds no such table."""
    rows: list[PacketRow] = []
    in_registry = False
    for line in readme_text.splitlines():
        if line.startswith("## "):
            in_registry = "registry" in line.lower()
            continue
        if not in_registry or not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] == "Language" or set(cells[1]) <= {"-", " "}:
            continue
        extensions = tuple(extension.strip().strip("`") for extension in cells[2].split(","))
        rows.append(PacketRow(cells[0], cells[1], extensions))
    return tuple(rows)


def row_for(rows: Sequence[PacketRow], language: str) -> PacketRow | None:
    """The row whose Language column names `language`, in any letter case."""
    wanted = language.casefold()
    return next((row for row in rows if row.language.casefold() == wanted), None)


def registry_extensions(readme_text: str) -> dict[str, str]:
    """Extension -> packet folder."""
    return {
        extension: row.folder
        for row in registry_rows(readme_text)
        for extension in row.extensions
    }

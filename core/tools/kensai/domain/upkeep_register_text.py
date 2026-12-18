"""Placing one exception's row in the upkeep register's text."""

from __future__ import annotations

import re

from kensai.domain.bookkeeping_shared import BookkeepingRefusal, line_ending

__all__ = [
    "UPKEEP_HEADER_ROW",
    "UPKEEP_REGISTER_INTRO",
    "UPKEEP_SEPARATOR_ROW",
    "place_upkeep_row",
    "upkeep_cell",
]

UPKEEP_HEADER_ROW = (
    "| Task | Rule it serves | Cadence | Last done | Next due | What reminds the owner |"
)
UPKEEP_SEPARATOR_ROW = "|---|---|---|---|---|---|"
UPKEEP_REGISTER_INTRO = (
    "# Upkeep register\n\n"
    "The rule for this register, what it holds and what each row says, is "
    "`<CORE>/doctrine/setup/kensaiapp_structure.md` \u00a7 App-level, at the "
    "`system/upkeep.md` entry.\n\n"
)
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_SEPARATOR_LINE = re.compile(r"^\|(?:\s*:?-+:?\s*\|){6}\s*$")


def upkeep_cell(value: str) -> str:
    return value.replace("|", "\\|")


def _rule_cell_of(row: str) -> str:
    cells = _UNESCAPED_PIPE.split(row)
    return cells[2].strip() if len(cells) > 2 else ""


def place_upkeep_row(path: str, old: str, row: str, rule_cell: str) -> tuple[str, str]:
    """The register's new text and the confirmation word (`written` or `replaced`)."""
    newline = line_ending(old)
    lines = old.splitlines(keepends=True)
    header = next((i for i, line in enumerate(lines) if line.rstrip() == UPKEEP_HEADER_ROW), None)
    if header is None:
        raise BookkeepingRefusal(f'{path} has no header row "{UPKEEP_HEADER_ROW}".')
    if header + 1 >= len(lines) or _SEPARATOR_LINE.match(lines[header + 1].rstrip()) is None:
        raise BookkeepingRefusal(
            f"{path}: the line after the header row is not the table's six-cell separator."
        )
    end = header + 2
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    matching = [
        i for i in range(header + 2, end) if _rule_cell_of(lines[i].rstrip("\r\n")) == rule_cell
    ]
    if len(matching) > 1:
        raise BookkeepingRefusal(
            f'{path} holds {len(matching)} rows whose "Rule it serves" cell is "{rule_cell}", '
            "so the tool cannot tell which one to replace."
        )
    if matching:
        kept_ending = lines[matching[0]][len(lines[matching[0]].rstrip("\r\n")) :]
        lines[matching[0]] = row + kept_ending
        return "".join(lines), "replaced"
    if end > 0 and not lines[end - 1].endswith("\n"):
        lines[end - 1] += newline
    lines.insert(end, row + newline)
    return "".join(lines), "written"

"""Writes a saved report into the export folder."""

from __future__ import annotations

from pathlib import Path

EXPORT_FOLDER = Path("exports")


def render(report_name: str, body: str) -> Path:
    """Write `body` to a file named after the report, and return where it went.

    The name is kept as the person gave it (FR-2).
    """
    target = EXPORT_FOLDER / f"{report_name}.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target

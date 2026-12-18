"""Tests of the reasoning-effort levels the commit builder admits, held to `commit_format.md`.

The levels live in `kensai.entrypoints.commit_builder.effort_levels`. The doctrine's Shape line
for the `Reasoning-Effort:` trailer must name exactly those, in that order.

WHY THIS FILE EXISTS: this test sat in `test_commit_builder_trailers.py`, which reaches the
builder's parser and `main`. It reads the constant from its own module, so it moved here with its
helper and its assertions unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path

from kensai.entrypoints.commit_builder import effort_levels

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _reasoning_effort_section():
    """`commit_format.md` § `Reasoning-Effort:` trailer, heading to the next heading."""
    doctrine = (
        _REPO_ROOT / "core" / "doctrine" / "governance" / "commit_format.md"
    ).read_text(encoding="utf-8")
    start = doctrine.index("### `Reasoning-Effort:` trailer")
    return doctrine[start:doctrine.index("\n### ", start + 1)]


def test_commit_format_shape_line_names_exactly_the_builders_admitted_set():
    section = _reasoning_effort_section()
    shape_lines = [line for line in section.splitlines() if line.startswith("**Shape:**")]
    assert len(shape_lines) == 1
    named = shape_lines[0].split("exactly one of", 1)[1].split(".", 1)[0]

    assert tuple(re.findall(r"`([a-z]+)`", named)) == effort_levels.REASONING_EFFORT_LEVELS
    assert "records `Reasoning-Effort: max`" in section

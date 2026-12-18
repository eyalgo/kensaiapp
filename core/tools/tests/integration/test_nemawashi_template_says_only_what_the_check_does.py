"""The seed template claims no more than the seed-item check does."""

from __future__ import annotations

from pathlib import Path

CORE = Path(__file__).resolve().parents[3]
TEMPLATE = CORE / "templates" / "journey-templates" / "nemawashi_template.md"


def test_the_template_does_not_say_one_line_per_station():
    assert "One line per station" not in TEMPLATE.read_text(encoding="utf-8")


def test_the_template_does_not_say_anything_is_never_refused():
    text = TEMPLATE.read_text(encoding="utf-8")

    assert "is never refused" not in text
    assert "is never refused" not in " ".join(text.split())

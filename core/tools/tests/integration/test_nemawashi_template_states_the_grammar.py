"""The seed template states the item grammar beside the two example items it shows."""

from __future__ import annotations

import re
from pathlib import Path

from kensai.domain.seed_items import parse_items

CORE = Path(__file__).resolve().parents[3]
TEMPLATE = CORE / "templates" / "journey-templates" / "nemawashi_template.md"

OWNING_MODULE = "core/tools/kensai/domain/seed_items.py"
NEW_ITEM_FORM = "- [ ] <slug> — <clause>"
EXAMPLE_ITEM = "- [ ] <station slug> — <what it reaches, in a clause>"


def _route_section(text: str) -> str:
    after_heading = text.split("\n## Stations", 1)[1]
    return after_heading.split("\n## ", 1)[0]


def test_the_route_section_states_the_grammar_inside_a_comment():
    route = _route_section(TEMPLATE.read_text(encoding="utf-8"))
    above_the_examples = route.split(f"\n{EXAMPLE_ITEM}\n", 1)[0]

    comments = re.findall(r"<!--.*?-->", above_the_examples, flags=re.DOTALL)
    stating = [text for text in comments if OWNING_MODULE in text and NEW_ITEM_FORM in text]

    assert len(stating) == 1


def test_the_template_yields_exactly_its_two_example_items():
    items = parse_items(TEMPLATE.read_text(encoding="utf-8"))

    assert [item.lines for item in items] == [(EXAMPLE_ITEM,), (EXAMPLE_ITEM,)]

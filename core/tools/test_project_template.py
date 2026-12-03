"""The project card template's field lines, pinned.

WHY THIS EXISTS
    `core/templates/project_template.md` is the one shape every project card is stamped from, and
    a field it carries is a field every card carries. The `**Behave:**` line says whether a
    product's behaviour is tested with Behave; it is stamped holding both forms, `behave` and
    `none — <reason>`, which reads as the call not made yet. The `**Unit-tier command:**` line
    names the command a task's suite runs use; it is stamped `none`, which changes nothing. The
    `**Language roots:**` line names the folder each language's frame goes to where no SDD units
    table places it; it is stamped empty, which names no root. These tests hold those lines where
    they sit, what they say, and the one list in doctrine that names the card's fields.

    Everything is read from committed files through this file's own location, as
    `test_templates_are_instance_neutral.py` does, and nothing else is touched.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "core" / "templates" / "project_template.md"
SETUP_SCOPE = REPO / "core" / "doctrine" / "setup" / "setup_scope.md"

BEHAVE_LABEL = "**Behave:**"
TEST_COMMAND_LABEL = "**Test command:**"
BEHAVE_VALUE = "behave | none — <reason>"
UNIT_TIER_LABEL = "**Unit-tier command:**"
UNIT_TIER_VALUE = "none"
LANGUAGES_LABEL = "**Languages:**"
LANGUAGE_ROOTS_LABEL = "**Language roots:**"
REQUIRED_FIELD = "Product path"
CARD_SECTION_HEADING = "### `system/projects/<name>/project.md`"


def _template_lines() -> list[str]:
    return TEMPLATE.read_text(encoding="utf-8").splitlines()


def _behave_line() -> str:
    return next(line for line in _template_lines() if line.startswith(BEHAVE_LABEL))


def _behave_comment() -> str:
    return _behave_line().split("<!--", 1)[1]


def test_the_card_template_holds_exactly_one_behave_line():
    behave_lines = [line for line in _template_lines() if line.startswith(BEHAVE_LABEL)]
    assert len(behave_lines) == 1


def test_the_behave_line_directly_follows_the_test_command_line():
    lines = _template_lines()
    test_command_at = next(i for i, line in enumerate(lines) if line.startswith(TEST_COMMAND_LABEL))
    assert lines[test_command_at + 1].startswith(BEHAVE_LABEL)


def test_the_behave_value_names_both_forms_and_makes_no_call():
    value = _behave_line().split(BEHAVE_LABEL, 1)[1].split("<!--")[0].strip()
    assert value == BEHAVE_VALUE


def test_the_behave_line_ends_with_an_inline_comment():
    line = _behave_line()
    assert "<!--" in line
    assert line.rstrip().endswith("-->")


def test_the_behave_comment_states_the_four_facts():
    comment = _behave_comment()
    anchors = {
        "what the line answers": "tested with Behave",
        "who makes the call": "Principal Architect",
        "the call is per product": "per product",
        "behave means needed": "`behave` means",
        "none means not needed, with the reason": "`none — <reason>` means",
        "one tool for every language": "one tool for every language",
        "no Behave per language": "no Behave per language",
    }
    missing = [fact for fact, anchor in anchors.items() if anchor not in comment]
    assert not missing, f"the Behave comment lost: {missing}"


def test_the_behave_comment_names_no_core_path():
    assert "core/" not in _behave_comment()


def _unit_tier_line() -> str:
    return next(line for line in _template_lines() if line.startswith(UNIT_TIER_LABEL))


def test_the_card_template_holds_exactly_one_unit_tier_line():
    unit_tier_lines = [line for line in _template_lines() if line.startswith(UNIT_TIER_LABEL)]
    assert len(unit_tier_lines) == 1


def test_the_unit_tier_line_directly_precedes_the_test_command_line():
    lines = _template_lines()
    unit_tier_at = lines.index(_unit_tier_line())
    assert lines[unit_tier_at + 1].startswith(TEST_COMMAND_LABEL)


def test_the_unit_tier_value_is_stamped_none():
    value = _unit_tier_line().split(UNIT_TIER_LABEL, 1)[1].split("<!--")[0].strip()
    assert value == UNIT_TIER_VALUE


def test_the_unit_tier_line_ends_with_its_one_inline_comment():
    line = _unit_tier_line()
    assert line.count("<!--") == 1 and line.count("-->") == 1
    assert line.rstrip().endswith("-->")


def test_the_unit_tier_comment_states_the_five_facts():
    comment = _unit_tier_line().split("<!--", 1)[1]
    anchors = {
        "what the field names": "the shell command that runs the product's unit tier",
        "where it runs": "runs from the same directory Test command: runs from",
        "a task's suite runs use it": (
            "every suite run a task makes in a change with planned tasks runs it in place of "
            "Test command:"),
        "the whole suite waits for the close": (
            "On every card the whole suite runs once, at the close"),
        "none or no line changes nothing": "`none`, or a card without this line, changes nothing",
        "what a task runs then": "each task runs the command its plan's verification gate names",
        "not read without a test command": (
            "On a card whose Test command: is `none` this line is not read"),
    }
    missing = [fact for fact, anchor in anchors.items() if anchor not in comment]
    assert not missing, f"the Unit-tier command comment lost: {missing}"


def _language_roots_line() -> str:
    return next(line for line in _template_lines() if line.startswith(LANGUAGE_ROOTS_LABEL))


def _language_roots_comment() -> str:
    return _language_roots_line().split("<!--", 1)[1]


def test_the_card_template_holds_exactly_one_language_roots_line():
    roots_lines = [line for line in _template_lines() if line.startswith(LANGUAGE_ROOTS_LABEL)]
    assert len(roots_lines) == 1


def test_the_language_roots_line_directly_follows_the_languages_line():
    lines = _template_lines()
    languages_at = next(i for i, line in enumerate(lines) if line.startswith(LANGUAGES_LABEL))
    assert lines[languages_at + 1].startswith(LANGUAGE_ROOTS_LABEL)


def test_the_language_roots_value_is_empty():
    value = _language_roots_line().split(LANGUAGE_ROOTS_LABEL, 1)[1].split("<!--")[0].strip()
    assert value == ""


def test_the_language_roots_line_ends_with_its_one_inline_comment():
    line = _language_roots_line()
    assert line.count("<!--") == 1 and line.count("-->") == 1
    assert line.rstrip().endswith("-->")


def test_the_language_roots_comment_states_the_grammar():
    comment = _language_roots_comment()
    anchors = {
        "comma-separated pairs": "comma-separated `<language>=<path>` pairs",
        "a language `Languages:` declares": "one that `Languages:` declares",
        "spelled as that line spells it": "spelled as that line spells it",
        "a bare product-root-relative path": "bare and relative to the product root",
        "no parent segment": "no `..`",
        "no leading slash": "no leading `/`",
        "dot means the product root": "`.` means the product root",
        "read only without a units table": (
            "read only where the SDD's § 3 units table does not place the frames"),
        "which products those are": "no SDD, or an SDD with no units table",
        "empty names no root": "An empty value names no root",
        "where frames go then": "each language's frame goes to the product root",
    }
    missing = [fact for fact, anchor in anchors.items() if anchor not in comment]
    assert not missing, f"the Language roots comment lost: {missing}"


def test_the_language_roots_comment_names_no_core_path():
    assert "core/" not in _language_roots_comment()


def _template_field_names() -> set[str]:
    labels = (re.match(r"\*\*([^:*]+):\*\*", line) for line in _template_lines())
    return {label.group(1) for label in labels if label}


def _card_section() -> str:
    lines = SETUP_SCOPE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(CARD_SECTION_HEADING))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("###")), len(lines))
    return " ".join(lines[start + 1 : end])


def _not_drift_checked_names() -> set[str]:
    listed = re.search(r"\(([^)]*)\) are \*\*not\*\* drift-checked", _card_section())
    assert listed, "the section no longer lists the fields that are not drift-checked"
    return set(re.findall(r"`([^`]+)`", listed.group(1)))


def test_the_not_drift_checked_list_names_every_template_field_but_product_path():
    assert _not_drift_checked_names() == _template_field_names() - {REQUIRED_FIELD}


def test_product_path_is_absent_from_the_not_drift_checked_list():
    assert REQUIRED_FIELD not in _not_drift_checked_names()


def test_the_section_still_states_the_required_field_and_the_not_drift_checked_sentence():
    section = _card_section()
    assert "Required field: `Product path:`" in section
    assert "**not** drift-checked" in section

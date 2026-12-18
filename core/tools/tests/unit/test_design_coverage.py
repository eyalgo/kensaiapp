"""Tests of the `Design coverage:` line over a change's plan and design."""

from __future__ import annotations

from kensai.domain import design_coverage as coverage
from kensai.domain.design_coverage import design_coverage
from kensai.domain.task_slice import Refusal, Slice

DESIGN = (
    b"# Design\n\n**Needs a plan:** yes\n\n## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
)
UNIT_DESIGN = (
    b"# Design\n\n**Needs a plan:** no \xe2\x80\x94 one piece\n"
    b"**Cites:**\n- design \xc2\xa7 2. Two\n- spec CP-2\n\n---\n\n"
    b"## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
)
CITES = b"**Cites:**\n- design \xc2\xa7 2. Two\n- spec CP-1\n- spec CP-3\n"


def task_block(number: int, cites: bytes = CITES) -> bytes:
    return (
        f"### Task {number}: a thing\n\n**Dependencies:** none\n".encode()
        + cites
        + b"\nbuild it\n\n#### Implement\n\nInfer.\n"
    )


def plan(*blocks: bytes) -> bytes:
    return b"# Plan\n\n## Project layout\n\nx\n\n" + b"\n".join(blocks)


def cites(*entries: str) -> bytes:
    return ("**Cites:**\n" + "".join(f"- {entry}\n" for entry in entries)).encode()


def refusal(found: Slice | Refusal) -> str:
    assert isinstance(found, Refusal), found
    return found.line


COVERED = "- Design coverage: the instruction covers change_design.md\n"


def omitted(*parts: str) -> str:
    named = ", ".join(f"§ {part}" for part in parts)
    return (
        f"- Design coverage: the instruction omits {named} of change_design.md, which no "
        "citation covers\n"
    )


def test_coverage_covers_when_every_numbered_part_is_cited() -> None:
    held = plan(
        task_block(1, cites("design § 1. One", "spec CP-1")),
        task_block(2, cites("design § 2. Two", "spec CP-2")),
    )

    assert design_coverage(held, DESIGN) == COVERED


def test_coverage_names_each_uncited_numbered_part_in_order() -> None:
    design = DESIGN + b"\n## 3. Three\n\nthird\n\n## Notes\n\nunnumbered\n"
    held = plan(task_block(1, cites("design § 2. Two", "spec CP-1")))

    assert design_coverage(held, design) == omitted("1. One", "3. Three")


def test_a_cited_sub_heading_reaches_its_own_lines() -> None:
    design = DESIGN + b"\n### Deeper\n\ninside two\n"

    line = line_for(design, "1. One", "Deeper")

    assert "§ Deeper" not in line
    assert line == omitted("2. Two (its text above its first sub-heading)")


def test_coverage_on_a_no_plan_design_counts_the_units_entries() -> None:
    held = plan(task_block(1, cites("design § 1. One", "spec CP-1")))

    assert design_coverage(held, UNIT_DESIGN) == omitted("1. One")


def test_coverage_of_a_plan_not_yet_written_omits_every_numbered_part() -> None:
    assert design_coverage(None, DESIGN) == omitted("1. One", "2. Two")


def test_coverage_with_no_design_is_refused() -> None:
    assert refusal(design_coverage(plan(task_block(1)), None)) == (
        "task_slice: refused coverage — the change holds no change_design.md"
    )


ONE = b"## 1. One\n\nfirst\n\n"
TWO_SUBS = b"## 2. Two\n\n### 2.1 A\n\na\n\n### 2.2 B\n\nb\n"
SIBLINGS = b"# Design\n\n**Needs a plan:** yes\n\n" + ONE + TWO_SUBS


def line_for(design: bytes, *cited: str) -> str | Refusal:
    """The coverage line for a one-task plan citing each of `cited` in `design`."""
    entries = [f"design § {heading}" for heading in cited]
    return design_coverage(plan(task_block(1, cites(*entries, "spec CP-1"))), design)


def test_one_cited_sub_heading_omits_its_uncited_sibling() -> None:
    assert line_for(SIBLINGS, "1. One", "2.1 A") == omitted("2.2 B")


def test_every_sub_heading_cited_covers_a_part_with_no_text_of_its_own() -> None:
    assert line_for(SIBLINGS, "1. One", "2.1 A", "2.2 B") == COVERED


def test_a_cited_numbered_part_covers_everything_under_it() -> None:
    assert line_for(SIBLINGS, "1. One", "2. Two") == COVERED


def test_a_parts_own_text_is_named_when_only_its_sub_heading_is_cited() -> None:
    design = ONE + b"## 2. Two\n\nintro\n\n### 2.1 A\n\na\n"

    assert line_for(design, "1. One", "2.1 A") == omitted(
        "2. Two (its text above its first sub-heading)"
    )


def test_an_uncited_part_is_named_whole_not_by_its_sub_headings() -> None:
    assert line_for(SIBLINGS, "1. One") == omitted("2. Two")


def test_a_deeper_sub_heading_cited_names_its_uncited_cousins() -> None:
    design = ONE + (
        b"## 2. Two\n\n### 2.1 A\n\n#### X\n\nx\n\n#### Y\n\ny\n\n### 2.2 B\n\nb\n"
    )

    assert line_for(design, "1. One", "X") == omitted("Y", "2.2 B")


def test_an_unnumbered_part_is_never_named() -> None:
    design = SIBLINGS + b"\n## Notes\n\nn\n"

    assert line_for(design, "1. One", "2. Two") == COVERED


def test_a_no_plan_design_counts_its_headers_entries_by_the_walk() -> None:
    design = (
        b"# Design\n\n**Needs a plan:** no \xe2\x80\x94 one piece\n"
        b"**Cites:**\n- design \xc2\xa7 2.1 A\n- spec CP-1\n\n" + ONE + TWO_SUBS
    )

    assert design_coverage(None, design) == omitted("1. One", "2.2 B")


def test_blank_lines_alone_above_a_sub_heading_are_no_own_text() -> None:
    design = b"## 2. Two\n\n   \n\t\n\n### 2.1 A\n\na\n"

    assert line_for(design, "2.1 A") == COVERED


def test_a_heading_inside_a_fence_is_text_not_a_sub_heading() -> None:
    design = b"## 2. Two\n\n```\n### Fenced\n```\n\n### 2.1 A\n\na\n"

    assert line_for(design, "2.1 A") == omitted("2. Two (its text above its first sub-heading)")


def test_items_stand_in_document_order_across_parts() -> None:
    design = (
        b"## 1. One\n\nintro\n\n### 1.1 A\n\na\n\n### 1.2 B\n\nb\n\n## 2. Two\n\nsecond\n"
    )

    assert line_for(design, "1.1 A") == omitted(
        "1. One (its text above its first sub-heading)", "1.2 B", "2. Two"
    )


def test_a_sub_heading_past_a_rule_line_is_outside_the_part() -> None:
    design = SIBLINGS + b"\n---\n\n### Aside\n\nnot in any part\n"

    assert line_for(design, "1. One", "2. Two") == COVERED


def test_a_sub_headings_own_text_is_named_at_any_depth() -> None:
    design = ONE + (
        b"## 2. Two\n\n### 2.1 A\n\nintro a\n\n#### X\n\nx\n\n#### Y\n\ny\n\n### 2.2 B\n\nb\n"
    )

    assert line_for(design, "1. One", "X", "2.2 B") == omitted(
        "2.1 A (its text above its first sub-heading)", "Y"
    )


def test_a_sub_heading_that_skips_a_level_stands_directly_under_its_part() -> None:
    design = ONE + b"## 2. Two\n\n#### X\n\nx\n\n### 2.1 A\n\na\n"

    assert line_for(design, "1. One", "2.1 A") == omitted("X")


def test_two_sub_headings_with_one_text_are_each_named() -> None:
    design = ONE + b"## 2. Two\n\n### Notes\n\na\n\n### Notes\n\nb\n\n### 2.1 A\n\nc\n"

    assert line_for(design, "1. One", "2.1 A") == omitted("Notes", "Notes")


def test_every_omission_line_is_change_texts() -> None:
    assert coverage.COVERAGE_NO_DESIGN == (
        "task_slice: refused coverage — the change holds no change_design.md"
    )
    assert coverage.DESIGN_COVERED == (
        "- Design coverage: the instruction covers change_design.md"
    )
    assert coverage.DESIGN_OMITTED == (
        "- Design coverage: the instruction omits {parts} of change_design.md, which no "
        "citation covers"
    )
    assert coverage.OWN_TEXT_OMITTED == "§ {heading} (its text above its first sub-heading)"

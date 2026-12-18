"""Tests of slicing one task, or the unit, out of a change's documents."""

from __future__ import annotations

import pytest
from kensai.domain import task_slice as slicing
from kensai.domain.task_slice import (
    Part,
    Refusal,
    Slice,
    Source,
    change_level,
    cited_design_headings,
    coverage_part,
    needs_no_plan,
    render,
    task_list,
    task_slice,
    unit_slice,
)

DESIGN = (
    b"# Design\n\n**Needs a plan:** yes\n\n## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
)
SPEC = (
    b"## Rules\n\n- **CP-1:** one\n  - nested\n- **CP-2:** two\n- **CP-3:** three\n"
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


def documents(design: bytes | None = DESIGN, spec: bytes | None = SPEC) -> dict:
    return {Source.DESIGN: design, Source.SPEC: spec}


def bodies(found: Slice | Refusal) -> list[bytes]:
    assert isinstance(found, Slice), found
    return [part.body for part in found.parts]


def refusal(found: Slice | Refusal) -> str:
    assert isinstance(found, Refusal), found
    return found.line


def cites(*entries: str) -> bytes:
    return ("**Cites:**\n" + "".join(f"- {entry}\n" for entry in entries)).encode()


def test_the_slice_holds_the_task_block_then_each_cited_part_in_entry_order() -> None:
    found = task_slice(plan(task_block(1)), documents(), 1)

    assert bodies(found) == [
        task_block(1),
        b"## 2. Two\n\nsecond\n",
        b"- **CP-1:** one\n  - nested\n",
        b"- **CP-3:** three\n",
    ]
    assert [part.heading for part in found.parts] == [
        "==> Task 1 — tl_instruction.md <==",
        "==> § 2. Two — change_design.md <==",
        "==> CP-1 — change_spec.md <==",
        "==> CP-3 — change_spec.md <==",
    ]


def test_the_slice_holds_no_part_the_task_does_not_cite() -> None:
    whole = b"".join(bodies(task_slice(plan(task_block(1)), documents(), 1)))

    assert b"## 1. One" not in whole
    assert b"CP-2" not in whole


def test_a_task_block_ends_before_trailing_blank_and_rule_lines() -> None:
    alone = task_slice(plan(task_block(1)), documents(), 1)
    followed = task_slice(plan(task_block(1) + b"\n---\n", task_block(2)), documents(), 1)

    assert bodies(followed) == bodies(alone)


def test_a_zero_form_cites_nothing_of_its_document() -> None:
    block = task_block(1, cites("design § 1. One", "spec none — no rule bears on it"))

    assert bodies(task_slice(plan(block), documents(), 1))[1:] == [b"## 1. One\n\nfirst\n"]


@pytest.mark.parametrize("held", [None, plan(task_block(1))])
def test_no_such_task_is_refused(held) -> None:
    line = refusal(task_slice(held, documents(), 7))

    assert line == (
        "task_slice: refused task 7 — the change holds no tl_instruction.md"
        if held is None
        else "task_slice: refused task 7 — tl_instruction.md holds no Task 7"
    )


def test_a_task_held_twice_is_refused() -> None:
    held = plan(task_block(1), task_block(1))

    assert refusal(task_slice(held, documents(), 1)) == (
        "task_slice: refused task 1 — tl_instruction.md holds Task 1 more than once"
    )


def test_a_task_with_no_cites_block_is_refused() -> None:
    held = plan(task_block(1, b""))

    assert refusal(task_slice(held, documents(), 1)) == (
        "task_slice: refused task 1 — it names no citation, because it has no **Cites:** line"
    )


@pytest.mark.parametrize(
    "entries, why",
    [
        (("design § 1. One",), "it names no citation of change_spec.md"),
        (("spec CP-1",), "it names no citation of change_design.md"),
        ((), "it names no citation of change_design.md or of change_spec.md"),
    ],
)
def test_a_task_with_no_entry_for_one_document_is_refused(entries, why) -> None:
    held = plan(task_block(1, cites(*entries)))

    assert refusal(task_slice(held, documents(), 1)) == f"task_slice: refused task 1 — {why}"


@pytest.mark.parametrize(
    "entry, why",
    [
        ("design § 9. Nine", "picks out no single part of change_design.md"),
        ("spec CP-9", "picks out no single part of change_spec.md"),
        ("prd CP-1", "names neither design nor spec"),
    ],
)
def test_an_entry_that_picks_out_nothing_is_refused_quoting_it(entry, why) -> None:
    held = plan(task_block(1, cites("design § 1. One", "spec CP-1", entry)))

    assert refusal(task_slice(held, documents(), 1)) == (
        f"task_slice: refused task 1 — the citation '- {entry}' {why}"
    )


def test_a_zero_form_beside_another_entry_is_refused() -> None:
    held = plan(task_block(1, cites("design § 1. One", "spec CP-1", "spec none — nothing")))

    assert refusal(task_slice(held, documents(), 1)) == (
        "task_slice: refused task 1 — the citation '- spec none — nothing' is a zero form "
        "beside another citation of change_spec.md"
    )


def test_an_entry_for_an_absent_document_is_refused() -> None:
    assert refusal(task_slice(plan(task_block(1)), documents(spec=None), 1)) == (
        "task_slice: refused task 1 — the citation '- spec CP-1' names change_spec.md, "
        "which the change does not hold"
    )


def test_the_entries_end_at_the_first_line_that_is_not_an_entry() -> None:
    # change_design.md § 2, the citation grammar: entries run "up to the first line that does
    # not begin `- `", so a later list in the task is not read as citations.
    held = plan(
        task_block(1, CITES + b"Also:\n- design \xc2\xa7 1. One\n")
        + b"\n#### Behaviours to verify\n\n- `test_a_thing` \xe2\x80\x94 layer 1\n"
    )

    assert bodies(task_slice(held, documents(), 1))[1:] == [
        b"## 2. Two\n\nsecond\n",
        b"- **CP-1:** one\n  - nested\n",
        b"- **CP-3:** three\n",
    ]


def test_a_cites_block_inside_a_fence_is_not_the_tasks_own() -> None:
    held = plan(task_block(1, b"```\n" + CITES + b"```\n"))

    assert "has no **Cites:** line" in refusal(task_slice(held, documents(), 1))


UNIT_DESIGN = (
    b"# Design\n\n**Needs a plan:** no \xe2\x80\x94 one piece\n"
    b"**Cites:**\n- design \xc2\xa7 2. Two\n- spec CP-2\n\n---\n\n## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
)


def test_a_unit_slice_holds_the_design_header_and_its_cited_parts() -> None:
    found = unit_slice(documents(design=UNIT_DESIGN))

    assert bodies(found) == [
        UNIT_DESIGN.split(b"\n\n---")[0] + b"\n",
        b"## 2. Two\n\nsecond\n",
        b"- **CP-2:** two\n",
    ]
    assert found.parts[0].heading == "==> Header — change_design.md <=="


@pytest.mark.parametrize(
    "design, why",
    [
        (None, "the change holds no change_design.md"),
        (
            DESIGN,
            "the Needs a plan: line of change_design.md does not read no, so the change is "
            "sliced by task",
        ),
    ],
)
def test_a_unit_on_a_design_that_needs_a_plan_is_refused(design, why) -> None:
    assert refusal(unit_slice(documents(design=design))) == f"task_slice: refused unit — {why}"


def test_a_unit_with_no_cites_block_is_refused_as_the_unit() -> None:
    design = b"# Design\n\n**Needs a plan:** no \xe2\x80\x94 one piece\n\n## 1. One\n\nfirst\n"

    assert refusal(unit_slice(documents(design=design))) == (
        "task_slice: refused unit — it names no citation, because it has no **Cites:** line"
    )


def test_needs_no_plan_reads_the_first_word_of_the_line() -> None:
    assert needs_no_plan(b"**Needs a plan:** no \xe2\x80\x94 why\n")
    assert not needs_no_plan(b"**Needs a plan:** yes \xe2\x80\x94 no doubt\n")
    assert not needs_no_plan(b"## 1. One\n")
    assert not needs_no_plan(None)


def test_the_change_level_part_is_every_line_outside_the_tasks() -> None:
    held = (
        b"# Plan\n\n## Project layout\n\nx\n\n## TL Review Notes\n\n- note\n\n"
        + task_block(1) + b"\n---\n\n" + task_block(2)
        + b"\n## Corrections owed while there\n\n- one\n"
    )

    assert change_level(held) == (
        b"# Plan\n\n## Project layout\n\nx\n\n## TL Review Notes\n\n- note\n\n"
        b"## Corrections owed while there\n\n- one\n"
    )


def test_the_change_level_part_of_no_plan_is_refused() -> None:
    assert refusal(change_level(None)) == (
        "task_slice: refused change-level — the change holds no tl_instruction.md"
    )


def test_cited_design_headings_reads_every_task_or_the_units_header() -> None:
    held = plan(
        task_block(1, cites("design § 1. One", "spec CP-1")),
        task_block(2, cites("design § 2. Two", "spec CP-2")),
    )

    assert [found.text for found in cited_design_headings(held, DESIGN)] == ["1. One", "2. Two"]
    assert [found.text for found in cited_design_headings(held, UNIT_DESIGN)] == ["2. Two"]
    assert [found.text for found in cited_design_headings(None, UNIT_DESIGN)] == ["2. Two"]
    assert cited_design_headings(None, DESIGN) == ()


def test_cited_design_headings_passes_over_an_entry_that_picks_out_no_part() -> None:
    held = plan(task_block(1, cites("design § 9. Nine", "design none — nothing", "spec CP-1")))

    assert cited_design_headings(held, DESIGN) == ()


def test_the_task_list_holds_every_number_past_a_gap() -> None:
    held = plan(task_block(1), task_block(2), task_block(4))

    assert task_list(held) == b"1\n2\n4\n"


def test_the_task_list_counts_a_gap_at_the_start() -> None:
    assert task_list(plan(task_block(2), task_block(3))) == b"2\n3\n"


def test_the_task_list_is_ascending_and_holds_a_number_once() -> None:
    held = plan(task_block(3), task_block(1), task_block(3))

    assert task_list(held) == b"1\n3\n"


def test_the_task_list_orders_by_number_not_by_text() -> None:
    held = plan(task_block(10), task_block(2))

    assert task_list(held) == b"2\n10\n"


def test_a_plan_with_no_task_lists_nothing() -> None:
    assert task_list(plan()) == b""


def test_the_task_list_of_no_plan_is_refused() -> None:
    assert task_list(None) == Refusal(slicing.TASKS_NO_PLAN)


RESULT = (
    b"Run: a.jsonl\n\nLanguage resolution:\n- python \xe2\x80\x94 declared\n- a clause\n\n"
    b"Step 1b review:\n- Design coverage: the instruction covers change_design.md\n\n"
    b"Made from:\n"
)


def test_a_counting_result_hands_its_block_and_its_coverage_line_as_saved() -> None:
    assert coverage_part(RESULT, True) == Part(
        "==> Saved review coverage <==",
        b"Language resolution:\n- python \xe2\x80\x94 declared\n- a clause\n"
        b"- Design coverage: the instruction covers change_design.md\n",
    )


@pytest.mark.parametrize("result, counts", [(RESULT, False), (None, False), (None, True)])
def test_a_result_that_does_not_count_hands_the_no_count_line(result, counts) -> None:
    assert coverage_part(result, counts).body == (
        b"No saved review result counts, so this slice holds no saved Language resolution: block "
        b"and no saved Design coverage: line.\n"
    )


def test_a_counting_result_with_no_coverage_line_hands_the_block_alone() -> None:
    result = b"Run: a\n\nLanguage resolution:\n- none\n\nMade from:\n"

    assert coverage_part(result, True).body == b"Language resolution:\n- none\n"


def test_coverage_part_hands_every_entry_past_a_blank_line() -> None:
    result = (
        b"Run: a\n\nLanguage resolution:\n- python\n\n- shell\n\n"
        b"Step 1b review:\n- Design coverage: ok\n"
    )

    assert coverage_part(result, True).body == (
        b"Language resolution:\n- python\n\n- shell\n- Design coverage: ok\n"
    )


def test_coverage_part_does_not_repeat_a_coverage_line_the_block_holds() -> None:
    block = b"Language resolution:\n- python\n- Design coverage: ok\n"
    result = b"Run: a\n\n" + block + b"\nStep 1b review:\n- x\n"

    assert coverage_part(result, True).body == block


def test_render_ends_a_body_with_no_final_newline_on_a_newline() -> None:
    found = Slice((Part("==> one <==", b"a"), Part("==> two <==", b"b\r\n")))

    assert render(found, Part("==> three <==", b"c\n")) == (
        b"==> one <==\na\n==> two <==\nb\r\n==> three <==\nc\n"
    )


def test_every_refusal_and_heading_line_is_change_texts() -> None:
    task = "task_slice: refused task {number} — "
    what = "task_slice: refused {what} — "
    assert slicing.TASKS_NO_PLAN == (
        "task_slice: refused tasks — the change holds no tl_instruction.md"
    )
    assert slicing.NO_PLAN == task + "the change holds no tl_instruction.md"
    assert slicing.NO_SUCH_TASK == task + "tl_instruction.md holds no Task {number}"
    assert slicing.TASK_HELD_TWICE == (
        task + "tl_instruction.md holds Task {number} more than once"
    )
    assert slicing.NO_CITES_LINE == (
        what + "it names no citation, because it has no **Cites:** line"
    )
    assert slicing.NO_CITATION_OF == what + "it names no citation of {document}"
    assert slicing.NO_CITATION_OF_EITHER == (
        what + "it names no citation of change_design.md or of change_spec.md"
    )
    assert slicing.NAMES_NEITHER == what + "the citation '{entry}' names neither design nor spec"
    assert slicing.ZERO_BESIDE_ANOTHER == (
        what + "the citation '{entry}' is a zero form beside another citation of {document}"
    )
    assert slicing.DOCUMENT_ABSENT == (
        what + "the citation '{entry}' names {document}, which the change does not hold"
    )
    assert slicing.PICKS_OUT_NO_PART == (
        what + "the citation '{entry}' picks out no single part of {document}"
    )
    assert slicing.UNIT_NO_DESIGN == (
        "task_slice: refused unit — the change holds no change_design.md"
    )
    assert slicing.UNIT_HAS_PLAN == (
        "task_slice: refused unit — the Needs a plan: line of change_design.md does not read no, "
        "so the change is sliced by task"
    )
    assert slicing.CHANGE_LEVEL_NO_PLAN == (
        "task_slice: refused change-level — the change holds no tl_instruction.md"
    )
    assert slicing.TASK_HEADING == "==> Task {number} — tl_instruction.md <=="
    assert slicing.HEADER_HEADING == "==> Header — change_design.md <=="
    assert slicing.CITED_HEADING == "==> {target} — {document} <=="
    assert slicing.COVERAGE_HEADING == "==> Saved review coverage <=="
    assert slicing.NO_COUNTING_RESULT == (
        "No saved review result counts, so this slice holds no saved Language resolution: block "
        "and no saved Design coverage: line."
    )

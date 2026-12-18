"""Characterization tests of `record_declarations`: the parser and the table of declared fields.

They pin today's scan as the module states it, and add no behaviour. What each real record reads as
is pinned by `test_record_readings.py` against its snapshot; these pin the parser and the table
themselves, on small bodies.
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest

import chain_development
import record_declarations as rd

TOOLS = Path(__file__).resolve().parent


def texts(lines) -> list[str]:
    return [line.text for line in lines]


def test_a_dressed_line_reads_undressed_and_keeps_its_raw_form():
    # Spec I-3: whitespace off, then `*`, `_` and the backtick off both ends, then whitespace off
    # again. The expected text is written out, never computed with the parser's own rule.
    bodies = ["**Integrity: pass**", "`Integrity: pass`", "_Integrity: pass_",
              "    Integrity: pass  ", "  ** Integrity: pass **  "]
    for raw in bodies:
        line = rd.parse(f"# report\n{raw}\n").one(rd.INTEGRITY)
        assert line == rd.Line(raw=raw, text="Integrity: pass")


def test_a_mention_inside_a_line_is_not_a_declaration():
    assert rd.parse("see Deferred: x").read(rd.DEFERRED) == ()


def test_an_asterisk_bullet_counts_and_a_dash_or_quote_does_not():
    assert texts(rd.parse("* Deferred: a").read(rd.DEFERRED)) == ["Deferred: a"]
    assert rd.parse("- Deferred: a").read(rd.DEFERRED) == ()
    assert rd.parse("> Deferred: a").read(rd.DEFERRED) == ()


def test_a_wrapped_prose_line_opening_with_a_quoted_prefix_is_read():
    # The reading's limit: it is not quote-aware, so a wrapped line that opens with a quoted
    # prefix is read as that field's line.
    record = rd.parse("`Deferred:` lines below")
    assert texts(record.read(rd.DEFERRED)) == ["Deferred:` lines below"]


def test_crlf_line_endings_read_like_lf():
    # `\r\n` splits like `\n`, so no line keeps a `\r`, and a closing line ending makes no empty
    # line.
    record = rd.parse("x\r\nIntegrity: pass\r\n")
    assert record.lines == rd.parse("x\nIntegrity: pass\n").lines
    assert record.lines == (rd.Line(raw="x", text="x"),
                            rd.Line(raw="Integrity: pass", text="Integrity: pass"))


def test_an_empty_body_has_no_lines():
    record = rd.parse("")
    assert record.lines == ()
    for field in rd.FIELDS:
        assert record.read(field) == ()
    assert record.one(rd.INTEGRITY) is None


def test_a_first_row_reads_only_the_first_match():
    record = rd.parse("Integrity: pass\nnote\nIntegrity: stopped\n")
    assert texts(record.read(rd.INTEGRITY)) == ["Integrity: pass"]
    assert record.one(rd.INTEGRITY) == rd.Line(raw="Integrity: pass", text="Integrity: pass")


def test_an_all_row_reads_every_match_in_body_order():
    record = rd.parse("Deferred: task 1\nprose\n\nDeferred: task 2\n")
    assert texts(record.read(rd.DEFERRED)) == ["Deferred: task 1", "Deferred: task 2"]


def test_one_on_an_all_row_is_refused():
    with pytest.raises(ValueError):
        rd.parse("Deferred: one\n").one(rd.DEFERRED)


def test_the_parsed_record_is_immutable():
    record = rd.parse("Integrity: pass\nDeferred: a\nDeferred: b\n")
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.lines = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.lines[0].text = "x"
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.lines[0].raw = "x"
    assert isinstance(record.lines, tuple)
    assert all(isinstance(record.read(field), tuple) for field in rd.FIELDS)


def test_the_table_states_todays_reading():
    expected = [
        ("LANGUAGE_RESOLUTION", "Language resolution", rd.Count.ALL),
        ("DEFERRED", "Deferred:", rd.Count.ALL),
        ("RELANE_NOTE", "- Task ", rd.Count.ALL),
        ("INTEGRITY", "Integrity:", rd.Count.FIRST),
        ("SECURITY", "Security:", rd.Count.FIRST),
        ("PUBLISHES_TEXT", "Publishes text:", rd.Count.FIRST),
        ("PLANNED_BY", "Planned by:", rd.Count.FIRST),
        ("REPAIR", "Repair:", rd.Count.FIRST),
        ("LANE_CHECK", "Lane check:", rd.Count.ALL),
        ("NEEDS_A_PLAN", "Needs a plan:", rd.Count.FIRST),
    ]
    # QA's seven rows follow these ten; the next tests pin them.
    assert [(f.name, f.prefix, f.count) for f in rd.FIELDS][:len(expected)] == expected
    for name, _prefix, _count in expected:
        assert getattr(rd, name) is next(f for f in rd.FIELDS if f.name == name)


def test_table_holds_no_suite_environment_or_failing_prefix():
    prefixes = [field.prefix for field in rd.FIELDS]
    assert not {"Suite:", "Environment:", "Failing:"} & set(prefixes)
    assert not any(hasattr(rd, name) for name in ("SUITE", "ENVIRONMENT", "FAILING"))
    assert len(set(prefixes)) == len(prefixes) == 17
    # The first-run placement went with the two fields that alone used it, so every field's lines
    # are read from anywhere in a record.
    assert not hasattr(rd, "Place")
    record = rd.parse("Deferred: a\nprose\n\nDeferred: b\n- Task 1 x\nsome\n- Task 2 y\n")
    assert texts(record.read(rd.DEFERRED)) == ["Deferred: a", "Deferred: b"]
    assert texts(record.read(rd.RELANE_NOTE)) == ["- Task 1 x", "- Task 2 y"]


def test_by_prefix_holds_seventeen_rows_each_its_own_prefixs():
    prefixes = [field.prefix for field in rd.FIELDS]
    assert len(set(prefixes)) == len(prefixes) == 17
    assert len(rd.BY_PREFIX) == 17
    assert all(rd.BY_PREFIX[field.prefix] is field for field in rd.FIELDS)
    with pytest.raises(TypeError):
        rd.BY_PREFIX["Integrity:"] = rd.SECURITY
    with pytest.raises(TypeError):
        del rd.BY_PREFIX["Integrity:"]


def test_needs_a_plan_reads_through_its_emphasis():
    for body in ("**Needs a plan:** no \u2014 x\n", "Needs a plan: **no**\n"):
        assert len(rd.parse(body).read(rd.NEEDS_A_PLAN)) == 1
    assert rd.BY_PREFIX["Needs a plan:"] is rd.NEEDS_A_PLAN


QA_BODY = (
    "Change: 2026-11-13_example\n"
    "Way in: behave in .behave\n"
    "Base commit: abc1234\n"
    "Red commit: def5678\n"
    "Scenario: features/a.feature:3 \u2014 new or changed \u2014 CP-1 \u2014 failed\n"
    "Scenario: features/a.feature:9 \u2014 kept \u2014 CP-2 \u2014 passed\n"
    "Scenario: features/b.feature:4 \u2014 new or changed \u2014 CP-3 \u2014 failed\n"
    "Review notes: none\n"
)


def test_a_qa_record_with_every_slot_reads_each_field():
    record = rd.parse(QA_BODY)
    assert record.one(rd.QA_CHANGE).text == "Change: 2026-11-13_example"
    assert record.one(rd.QA_WAY_IN).text == "Way in: behave in .behave"
    assert record.one(rd.QA_BASE).text == "Base commit: abc1234"
    assert record.one(rd.QA_RED).text == "Red commit: def5678"
    assert record.one(rd.QA_REVIEW).text == "Review notes: none"


def test_scenario_lines_are_all_read_in_order():
    scenarios = rd.parse(QA_BODY).read(rd.QA_SCENARIO)
    assert [line.text.split(" \u2014 ")[0] for line in scenarios] == [
        "Scenario: features/a.feature:3", "Scenario: features/a.feature:9",
        "Scenario: features/b.feature:4"]
    with pytest.raises(ValueError):
        rd.parse(QA_BODY).one(rd.QA_SCENARIO)


def test_qa_record_slots_are_the_seven_fields_in_the_records_order():
    assert [field.prefix for field in rd.QA_RECORD_SLOTS] == [
        "Change:", "Way in:", "Base commit:", "Red commit:", "Scenario:", "No reach:",
        "Review notes:"]
    assert [field.count for field in rd.QA_RECORD_SLOTS] == [
        rd.Count.FIRST, rd.Count.FIRST, rd.Count.FIRST, rd.Count.FIRST, rd.Count.ALL,
        rd.Count.FIRST, rd.Count.FIRST]
    assert set(rd.QA_RECORD_SLOTS) <= set(rd.FIELDS)


def test_the_two_record_forms_hold_their_slots_in_table_order():
    assert rd.QA_RED_RECORD == (
        rd.QA_CHANGE, rd.QA_WAY_IN, rd.QA_BASE, rd.QA_RED, rd.QA_SCENARIO, rd.QA_REVIEW)
    assert rd.QA_NO_REACH_RECORD == (
        rd.QA_CHANGE, rd.QA_WAY_IN, rd.QA_BASE, rd.QA_NO_REACH, rd.QA_REVIEW)
    for form in (rd.QA_RED_RECORD, rd.QA_NO_REACH_RECORD):
        positions = [rd.QA_RECORD_SLOTS.index(field) for field in form]
        assert positions == sorted(positions)
        assert set(form) <= set(rd.QA_RECORD_SLOTS)


def test_a_no_reach_line_reads_through_its_emphasis():
    body = "**No reach: no HTTP request reaches a check's report**\n"
    line = rd.parse(body).one(rd.QA_NO_REACH)
    assert line.text == "No reach: no HTTP request reaches a check's report"


def test_a_qa_prefix_never_reads_another_fields_line():
    body = "Integrity: pass\nDeferred: task 1 \u2014 blocked\n"
    record = rd.parse(body)
    for field in rd.QA_RECORD_SLOTS:
        assert record.read(field) == ()
    assert texts(record.read(rd.INTEGRITY)) == ["Integrity: pass"]
    assert texts(record.read(rd.DEFERRED)) == ["Deferred: task 1 \u2014 blocked"]


def test_every_prefix_the_chain_names_is_a_row():
    steps = chain_development.CHANGE_STEPS + chain_development.WALK_STEPS
    named = {step.declared_prefix for step in steps if step.declared_prefix}
    named |= {step.runs_when.prefix for step in steps if step.runs_when is not None}
    assert named, "the chain names no prefix, so this test would pass over nothing"
    assert named <= set(rd.BY_PREFIX)


def test_lane_check_reads_every_line_undressed():
    one = rd.parse("Integrity: pass\n**Lane check: small**\n")
    assert texts(one.read(rd.LANE_CHECK)) == ["Lane check: small"]
    two = rd.parse(
        "`Lane check: small`\nprose\nLane check: full \u2014 clause 3: a premise fails\n")
    assert texts(two.read(rd.LANE_CHECK)) == [
        "Lane check: small", "Lane check: full \u2014 clause 3: a premise fails"]


def test_a_line_that_only_mentions_lane_check_is_not_one():
    assert rd.parse("see the Lane check: line above\n").read(rd.LANE_CHECK) == ()


def test_lane_check_is_in_the_by_prefix_table():
    assert rd.BY_PREFIX["Lane check:"] is rd.LANE_CHECK
    assert rd.LANE_CHECK.count is rd.Count.ALL


def _imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def _tool_modules() -> set[str]:
    """Every tool module on disk, read from the folder rather than listed."""
    return {path.stem for path in TOOLS.glob("*.py")}


def test_the_parser_imports_no_engine_and_the_builder_no_chain():
    parser = _imported_modules(TOOLS / "record_declarations.py")
    assert not parser & {"chain_development", "chain", "commit_builder"}
    # change_design.md §3: "The module imports no other tool."
    assert not parser & (_tool_modules() - {"record_declarations"})
    builder = set().union(*(_imported_modules(path) for path in
                            (TOOLS / "kensai/entrypoints/commit_builder").glob("*.py")))
    assert "record_declarations" not in builder
    assert "chain_development" not in builder


def test_no_reader_writes_a_rows_prefix_of_its_own():
    # change_spec.md § Structural Goal: the table "is the one place each prefix string is
    # written". Every tool that reads through the parser is found on disk by its import, and none
    # of them may hold a row's prefix as a string literal of its own: it takes `<ROW>.prefix`.
    prefixes = {field.prefix for field in rd.FIELDS}
    readers = [path for path in sorted(TOOLS.glob("*.py"))
               if not path.name.startswith("test_") and path.stem != "record_declarations"
               and "record_declarations" in _imported_modules(path)]
    assert "chain_development" in {path.stem for path in readers}
    written = [
        f"{path.name}:{node.lineno}: {node.value!r}"
        for path in readers
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Constant) and node.value in prefixes
    ]
    assert written == []

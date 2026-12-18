"""Tests of the saved review result: the record of what it was made from, and its standing."""

from __future__ import annotations

import hashlib

import pytest
from kensai.domain.review_result import (
    DOCUMENTS,
    Standing,
    language_block,
    made_from,
    standing,
)

PLAN, DESIGN, SPEC = DOCUMENTS
BYTES = {PLAN: b"plan\n", DESIGN: b"design\n", SPEC: b"spec\n"}
FIELDS = (
    "Run: claude-20261216.phases.jsonl\n\nLanguage resolution:\n- Python\n\n"
    "Step 1b review:\n- Design coverage: ok\n\n"
)


def _saved(documents=BYTES, fields: str = FIELDS) -> str:
    return fields + made_from(documents)


def _record_lines(documents=BYTES) -> list[str]:
    return made_from(documents).splitlines()


def _with_record(lines: list[str]) -> str:
    return FIELDS + "".join(f"{line}\n" for line in lines)


def test_no_text_is_unsaved() -> None:
    assert standing(None, BYTES) is Standing.UNSAVED


def test_a_result_with_no_run_line_is_unsaved() -> None:
    text = _saved(fields="Language resolution:\n- Python\n\n")

    assert standing(text, BYTES) is Standing.UNSAVED


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(
            "Run: none\n\nLanguage resolution:\n\nStep 1b review:\n- x\n\n", id="no-entry"
        ),
        pytest.param("Run: none\n\nLanguage resolution:\n", id="ends-the-file"),
    ],
)
def test_a_result_with_no_language_entry_is_unsaved(fields: str) -> None:
    # The record follows, and its `Made from:` line does not begin `- `.
    assert standing(_saved(fields=fields), BYTES) is Standing.UNSAVED


def test_a_result_with_no_record_has_no_record() -> None:
    assert standing(FIELDS, BYTES) is Standing.NO_RECORD


def _swapped() -> list[str]:
    header, plan, design, spec = _record_lines()
    return [header, design, plan, spec]


def _hash_changed(change) -> list[str]:
    header, plan, design, spec = _record_lines()
    name, _, digest = plan.rpartition(" ")
    return [header, f"{name} {change(digest)}", design, spec]


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(_swapped(), id="out-of-order"),
        pytest.param(_hash_changed(lambda digest: digest[:-1]), id="short-hash"),
        pytest.param(_hash_changed(str.upper), id="uppercase-hash"),
        pytest.param(_record_lines()[:-1], id="missing-entry"),
        pytest.param(_record_lines() + _record_lines(), id="two-blocks"),
        pytest.param(["Made from: these", *_record_lines()[1:]], id="header-with-more"),
    ],
)
def test_an_unreadable_record_is_no_record(lines: list[str]) -> None:
    assert standing(_with_record(lines), BYTES) is Standing.NO_RECORD


def test_blank_lines_between_entries_leave_the_record_readable() -> None:
    spaced = [part for line in _record_lines() for part in (line, "")]

    assert standing(_with_record(spaced), BYTES) is Standing.COUNTS


def test_the_record_may_sit_anywhere_in_the_file() -> None:
    text = made_from(BYTES) + "\n" + FIELDS + "A line after everything.\n"

    assert standing(text, BYTES) is Standing.COUNTS


@pytest.mark.parametrize(
    "run", ["none", "claude-20261216.phases.jsonl", "another-run.phases.jsonl"]
)
def test_a_matching_record_counts_whatever_the_run_line_names(run: str) -> None:
    fields = f"Run: {run}\n\nLanguage resolution:\n- Python\n\n"

    assert standing(_saved(fields=fields), BYTES) is Standing.COUNTS


@pytest.mark.parametrize("name", DOCUMENTS)
def test_a_changed_document_is_stale(name: str) -> None:
    assert standing(_saved(), {**BYTES, name: b"edited\n"}) is Standing.STALE


def test_a_document_that_appears_is_stale() -> None:
    assert standing(_saved({**BYTES, PLAN: None}), BYTES) is Standing.STALE


def test_a_document_that_disappears_is_stale() -> None:
    assert standing(_saved(), {**BYTES, PLAN: None}) is Standing.STALE


def test_bytes_changed_and_put_back_count() -> None:
    saved = _saved()

    assert standing(saved, {**BYTES, DESIGN: b"edited\n"}) is Standing.STALE
    assert standing(saved, {**BYTES, DESIGN: bytes(BYTES[DESIGN])}) is Standing.COUNTS


def test_an_empty_document_is_not_absent() -> None:
    empty = {**BYTES, PLAN: b""}

    assert f"- {PLAN}: sha256 {hashlib.sha256(b'').hexdigest()}" in made_from(empty)
    assert standing(_saved(empty), empty) is Standing.COUNTS
    assert standing(_saved({**BYTES, PLAN: None}), empty) is Standing.STALE


def test_made_from_renders_one_line_per_document() -> None:
    block = made_from({**BYTES, DESIGN: None})

    assert block == (
        "Made from:\n"
        f"- tl_instruction.md: sha256 {hashlib.sha256(BYTES[PLAN]).hexdigest()}\n"
        "- change_design.md: absent\n"
        f"- change_spec.md: sha256 {hashlib.sha256(BYTES[SPEC]).hexdigest()}\n"
    )


_HEAD = b"Run: a\n\n"
_BLOCK = b"Language resolution:\n- python\n- a clause\n"


def test_language_block_ends_at_the_step_1b_line() -> None:
    result = _HEAD + _BLOCK + b"\nStep 1b review:\n- x\n\nMade from:\n"

    assert language_block(result) == _BLOCK


def test_language_block_ends_at_made_from_when_it_comes_first() -> None:
    result = b"Language resolution:\r\n- python\r\nMade from:\r\n- x\r\nStep 1b review:\r\n"

    assert language_block(result) == b"Language resolution:\r\n- python\r\n"


def test_language_block_runs_to_the_end_of_the_file() -> None:
    assert language_block(_HEAD + _BLOCK) == _BLOCK


def test_language_block_keeps_blank_lines_inside_it() -> None:
    block = b"Language resolution:\n\n- python\n\n- shell\n"

    assert language_block(_HEAD + block + b"Step 1b review:\n") == block


def test_language_block_drops_trailing_blank_lines() -> None:
    assert language_block(_BLOCK + b"\n  \n\r\n") == _BLOCK


def test_language_block_keeps_saved_bytes() -> None:
    block = b"Language resolution:\r\n- caf\xe9\r\n"

    assert language_block(_HEAD + block + b"\r\nStep 1b review:\r\n") == block


@pytest.mark.parametrize(
    "block",
    [
        pytest.param(b"Language resolution:\n- none \xe2\x80\x94 no language\n", id="none"),
        pytest.param(b"Language resolution:\n- go\n- no packet for this language\n", id="floor"),
    ],
)
def test_language_block_hands_a_none_result_and_a_floor_result_as_saved(block: bytes) -> None:
    assert language_block(_HEAD + block + b"\nStep 1b review:\n") == block


def test_language_block_of_a_result_with_no_heading_is_empty() -> None:
    assert language_block(b"Run: a\n\nStep 1b review:\n- x\n") == b""

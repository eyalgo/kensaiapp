"""Tests for change_step_reading: the rules that read a change walk's state file, and its port."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.adapters.journey import DiskChangeStateFiles
from kensai_mcp.domain.journey.change_step_reading import (
    ChangeStatus,
    ChangeStepReader,
    ChangeStepReading,
    PendingStep,
)
from kensai_mcp.ports.journey import ChangeStateFiles

ROOT = Path("/some/instance")
PROJECT = "widgets"
STATE_FILE = ROOT / "system" / "logs" / "chain-change-widgets-state.json"
WALK_STATE_FILE = ROOT / "system" / "logs" / "chain-walk-widgets-state.json"


def _files(*, text: str | None = None, raises: BaseException | None = None):
    """A checked mock of the port: it refuses a call the real class would refuse."""
    files = create_autospec(ChangeStateFiles, spec_set=True, instance=True)
    if raises is not None:
        files.read_text.side_effect = raises
    else:
        files.read_text.return_value = text
    return files


def _read(text: str | None = None, *, raises: BaseException | None = None) -> ChangeStepReading:
    return ChangeStepReader(_files(text=text, raises=raises)).read(ROOT, PROJECT)


def _walk(**fields) -> str:
    """The text of a change walk's state file; `fields` override or add to a running walk's."""
    walk = {"chain_name": "change", "audits": {}, "ended": None, "pending": {}}
    walk.update(fields)
    return json.dumps(walk)


def _pending(*entries: tuple[str, object]) -> dict:
    return {"pending": dict(entries)}


def _entry(step: str) -> dict:
    return {"step": step, "audited": None, "identity": ""}


NON_RUNNING_CASES = {
    "no-state-file": lambda: _read(raises=FileNotFoundError()),
    "unreadable": lambda: _read("not json"),
    "not-a-change-walk": lambda: _read("[]"),
    "ended": lambda: _read(_walk(ended="sealed")),
    "nothing-pending": lambda: _read(_walk()),
}


def test_the_reader_makes_one_read_on_each_of_the_two_state_files_under_the_root():
    files = _files(text=_walk())

    ChangeStepReader(files).read(ROOT, PROJECT)

    assert files.mock_calls == [call.read_text(STATE_FILE), call.read_text(WALK_STATE_FILE)]


def test_a_missing_state_file_is_no_state_file():
    reading = _read(raises=FileNotFoundError())

    assert reading.status is ChangeStatus.NO_STATE_FILE
    assert reading.steps == ()


def test_a_read_that_fails_otherwise_is_unreadable():
    undecodable = UnicodeDecodeError("utf-8", b"", 0, 1, "x")
    for error in (PermissionError(), ValueError("bad"), undecodable):
        reading = _read(raises=error)

        assert reading.status is ChangeStatus.UNREADABLE, error
        assert reading.steps == ()


def test_a_project_name_holding_a_nul_is_unreadable_not_a_raise():
    files = _files()
    files.read_text.side_effect = ValueError("embedded null byte")

    reading = ChangeStepReader(files).read(ROOT, "wid\x00gets")

    assert reading.status is ChangeStatus.UNREADABLE
    assert reading.steps == ()


def test_text_that_is_not_json_is_unreadable():
    assert _read("not json").status is ChangeStatus.UNREADABLE


def test_json_that_is_not_an_object_is_not_a_change_walk():
    for text in ("[]", "null", "7", '"a string"'):
        reading = _read(text)

        assert reading.status is ChangeStatus.NOT_A_CHANGE_WALK, text
        assert reading.steps == ()


def test_a_definition_walk_is_not_a_change_walk():
    text = json.dumps({"spine": ["a"], "ended": None, "pending": {"x": _entry("x")}})

    assert _read(text).status is ChangeStatus.NOT_A_CHANGE_WALK


def test_an_object_holding_rows_is_not_a_change_walk_even_with_audits():
    text = json.dumps({"rows": [], "audits": {}, "ended": None, "pending": {"x": _entry("x")}})

    assert _read(text).status is ChangeStatus.NOT_A_CHANGE_WALK


def test_a_walk_with_an_end_is_ended():
    for ended in ("sealed", ""):
        reading = _read(_walk(ended=ended, **_pending(("design", _entry("design")))))

        assert reading.status is ChangeStatus.ENDED, ended
        assert reading.steps == ()


def test_a_walk_with_no_end_and_nothing_pending_is_nothing_pending():
    for pending in ({}, [], "design"):
        reading = _read(_walk(pending=pending))

        assert reading.status is ChangeStatus.NOTHING_PENDING, pending
        assert reading.steps == ()


def test_a_pending_step_is_named_with_the_run_it_is_keyed_by():
    reading = _read(_walk(**_pending(("design", _entry("design")))))

    assert reading.status is ChangeStatus.RUNNING
    assert reading.steps == (PendingStep(step="design", run="design"),)


def test_an_audit_run_is_named_by_its_step_not_its_run():
    reading = _read(_walk(**_pending(("audit-development-design", _entry("audit")))))

    assert reading.steps == (PendingStep(step="audit", run="audit-development-design"),)


def test_a_step_the_chain_table_lacks_is_named_as_recorded():
    reading = _read(_walk(**_pending(("repair", _entry("repair")))))

    assert reading.steps == (PendingStep(step="repair", run="repair"),)


def test_several_pending_steps_come_back_in_the_files_order():
    reading = _read(_walk(**_pending(("plan", _entry("plan")), ("content", _entry("content")))))

    assert sorted(step.run for step in reading.steps) == ["content", "plan"]
    assert [step.run for step in reading.steps] == ["plan", "content"]
    assert [step.step for step in reading.steps] == ["plan", "content"]


def test_a_pending_entry_with_no_step_is_named_by_its_key():
    reading = _read(_walk(**_pending(("odd-run", {"audited": None}))))

    assert reading.steps == (PendingStep(step="odd-run", run="odd-run"),)


def test_a_pending_entry_whose_step_is_empty_or_not_a_string_is_named_by_its_key():
    reading = _read(
        _walk(
            **_pending(
                ("empty", {"step": ""}),
                ("number", {"step": 7}),
                ("scalar", "not an object"),
            )
        )
    )

    assert reading.steps == (
        PendingStep(step="empty", run="empty"),
        PendingStep(step="number", run="number"),
        PendingStep(step="scalar", run="scalar"),
    )


def test_every_status_but_running_has_no_steps():
    for name, case in NON_RUNNING_CASES.items():
        reading = case()

        assert reading.status.value == name
        assert reading.steps == (), name


def test_the_reading_carries_the_root_and_the_state_file_it_read():
    cases = [*(case() for case in NON_RUNNING_CASES.values())]
    cases.append(_read(_walk(**_pending(("design", _entry("design"))))))

    for reading in cases:
        assert reading.project == PROJECT
        assert reading.instance_root == ROOT
        assert reading.state_file == STATE_FILE


def test_a_state_file_that_is_not_utf8_is_unreadable_through_the_real_port(tmp_path):
    logs = tmp_path / "system" / "logs"
    logs.mkdir(parents=True)
    state = logs / "chain-change-widgets-state.json"
    # Valid JSON in Latin-1: a port that replaced the bad byte would read it as a running walk.
    walk = _walk(**_pending(("design", _entry("design")))).replace("design", "désign", 1)
    state.write_bytes(walk.encode("latin-1"))

    with pytest.raises(UnicodeDecodeError):
        DiskChangeStateFiles().read_text(state)
    reading = ChangeStepReader(DiskChangeStateFiles()).read(tmp_path, PROJECT)

    assert reading.status is ChangeStatus.UNREADABLE
    assert reading.steps == ()


def test_a_rewritten_file_is_read_afresh_by_the_same_reader(tmp_path):
    logs = tmp_path / "system" / "logs"
    logs.mkdir(parents=True)
    state = logs / "chain-change-widgets-state.json"
    reader = ChangeStepReader(DiskChangeStateFiles())

    state.write_text(_walk(**_pending(("design", _entry("design")))), encoding="utf-8")
    first = reader.read(tmp_path, PROJECT)
    state.write_text(_walk(**_pending(("plan", _entry("plan")))), encoding="utf-8")
    second = reader.read(tmp_path, PROJECT)

    assert [step.step for step in first.steps] == ["design"]
    assert [step.step for step in second.steps] == ["plan"]

"""Tests for the two public functions `ChangeStepReader.read` is composed of."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from kensai_mcp.domain.journey.change_step_reading import (
    STATE_FILE_NAME,
    ChangeStatus,
    ChangeStepReader,
    ChangeStepReading,
    LoadedState,
    PendingStep,
    change_walk_status,
    load_state,
)
from kensai_mcp.ports.journey import ChangeStateFiles

ROOT = Path("/some/instance")
PROJECT = "widgets"
STATE_FILE = ROOT / "system" / "logs" / STATE_FILE_NAME.format(project=PROJECT)


def _files(*, text: str | None = None, raises: BaseException | None = None):
    """A checked mock of the port: it refuses a call the real class would refuse."""
    files = create_autospec(ChangeStateFiles, spec_set=True, instance=True)
    if raises is not None:
        files.read_text.side_effect = raises
    else:
        files.read_text.return_value = text
    return files


def _walk(**fields) -> dict:
    """A running change walk's parsed state; `fields` override or add to it."""
    walk = {"chain_name": "change", "audits": {}, "ended": None, "pending": {}}
    walk.update(fields)
    return walk


def test_load_state_gives_no_state_file_for_a_missing_file():
    loaded = load_state(_files(raises=FileNotFoundError()), STATE_FILE)

    assert loaded.failure is ChangeStatus.NO_STATE_FILE
    assert loaded.value is None


@pytest.mark.parametrize(
    "error",
    [
        PermissionError(),
        UnicodeDecodeError("utf-8", b"", 0, 1, "x"),
        ValueError("embedded null byte"),
        RecursionError(),
    ],
    ids=["OSError", "UnicodeDecodeError", "ValueError", "RecursionError"],
)
def test_load_state_gives_unreadable_for_an_unreadable_file(error):
    loaded = load_state(_files(raises=error), STATE_FILE)

    assert loaded.failure is ChangeStatus.UNREADABLE
    assert loaded.value is None


def test_load_state_gives_unreadable_for_text_that_is_not_json():
    loaded = load_state(_files(text="not json"), STATE_FILE)

    assert loaded.failure is ChangeStatus.UNREADABLE
    assert loaded.value is None


@pytest.mark.parametrize(
    "parsed", [{"audits": {}}, [1, 2], 7], ids=["object", "list", "bare scalar"]
)
def test_load_state_gives_the_parsed_value_and_no_failure_for_json(parsed):
    loaded = load_state(_files(text=json.dumps(parsed)), STATE_FILE)

    assert loaded == LoadedState(failure=None, value=parsed)


def test_load_state_raises_nothing_else():
    with pytest.raises(KeyError):
        load_state(_files(raises=KeyError("x")), STATE_FILE)


@pytest.mark.parametrize("value", [[], "walk", None], ids=["list", "string", "None"])
def test_change_walk_status_gives_not_a_change_walk_for_a_value_that_is_not_an_object(value):
    assert change_walk_status(value) == (ChangeStatus.NOT_A_CHANGE_WALK, ())


@pytest.mark.parametrize(
    "value",
    [{"rows": [], "audits": {}}, {}],
    ids=["rows beside audits", "no audits"],
)
def test_change_walk_status_gives_not_a_change_walk_for_an_object_with_rows_or_without_audits(
    value,
):
    assert change_walk_status(value) == (ChangeStatus.NOT_A_CHANGE_WALK, ())


@pytest.mark.parametrize("end", ["halted", ""])
def test_change_walk_status_gives_ended_for_any_end_that_is_not_null(end):
    walk = _walk(ended=end, pending={"specs": {"step": "specs"}})

    assert change_walk_status(walk) == (ChangeStatus.ENDED, ())


@pytest.mark.parametrize(
    "fields",
    [{}, {"pending": {}}, {"pending": "specs"}],
    ids=["absent", "empty", "not an object"],
)
def test_change_walk_status_gives_nothing_pending_for_an_absent_or_empty_or_non_object_pending(
    fields,
):
    walk = _walk(**fields)
    if not fields:
        del walk["pending"]

    assert change_walk_status(walk) == (ChangeStatus.NOTHING_PENDING, ())


def test_change_walk_status_gives_running_with_one_step_per_pending_key_in_file_order():
    walk = _walk(
        pending={
            "audit-b": {"step": "audit"},
            "audit-a": {"step": "audit"},
            "plain": {},
        }
    )

    assert change_walk_status(walk) == (
        ChangeStatus.RUNNING,
        (
            PendingStep("audit", "audit-b"),
            PendingStep("audit", "audit-a"),
            PendingStep("plain", "plain"),
        ),
    )


def _composition(files, instance_root: Path, project: str) -> ChangeStepReading:
    state_file = instance_root / "system" / "logs" / STATE_FILE_NAME.format(project=project)
    loaded = load_state(files, state_file)
    if loaded.failure is not None:
        return ChangeStepReading(project, instance_root, state_file, loaded.failure, ())
    status, steps = change_walk_status(loaded.value)
    return ChangeStepReading(project, instance_root, state_file, status, steps)


READ_FIXTURES = {
    "missing": {"raises": FileNotFoundError()},
    "unreadable": {"text": "not json"},
    "rows": {"text": json.dumps({"rows": [], "audits": {}})},
    "no audits": {"text": json.dumps({"ended": None})},
    "ended": {"text": json.dumps(_walk(ended="sealed"))},
    "nothing pending": {"text": json.dumps(_walk())},
    "running": {
        "text": json.dumps(
            _walk(pending={"audit-a": {"step": "audit"}, "audit-b": {"step": "audit"}})
        )
    },
}


@pytest.mark.parametrize("fixture", READ_FIXTURES.values(), ids=READ_FIXTURES.keys())
def test_read_equals_the_composition_of_the_two_functions_for_every_existing_fixture(fixture):
    files = _files(**fixture)

    assert ChangeStepReader(files).read(ROOT, PROJECT) == _composition(files, ROOT, PROJECT)

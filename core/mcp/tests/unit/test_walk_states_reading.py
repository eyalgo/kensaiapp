"""Tests for walk_states_reading: the four state files of one project, read through one port."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from kensai_mcp.domain.journey.change_step_reading import (
    ChangeStatus,
    ChangeStepReader,
    PendingStep,
)
from kensai_mcp.ports.journey import ChangeStateFiles
from kensai_mcp.domain.journey.walk_states_reading import (
    STATE_FILE_NAMES,
    DocumentStep,
    QueueRowStep,
    WalkCase,
    WalkKind,
    WalkState,
    WalkStatesReader,
)

ROOT = Path("/some/instance")
PROJECT = "widgets"
LOGS = ROOT / "system" / "logs"
WALK_FILE = LOGS / "chain-walk-widgets-state.json"
CHANGE_FILE = LOGS / "chain-change-widgets-state.json"
BUILD_IDEA_FILE = LOGS / "build-idea-widgets-state.json"
PRODUCT_DOCS_FILE = LOGS / "chain-widgets-state.json"


def _files(contents: dict[Path, object] | None = None, *, raises: BaseException | None = None):
    """A checked mock of the port answering per path: a path it holds nothing for is missing.

    A value that is a str is the file's text, any other value is dumped as JSON, and an exception
    is raised when the file is read.
    """
    files = create_autospec(ChangeStateFiles, spec_set=True, instance=True)
    contents = contents or {}

    def read_text(path: Path) -> str:
        if raises is not None:
            raise raises
        if path not in contents:
            raise FileNotFoundError(path)
        value = contents[path]
        if isinstance(value, BaseException):
            raise value
        return value if isinstance(value, str) else json.dumps(value)

    files.read_text.side_effect = read_text
    return files


def _read(contents: dict[Path, object] | None = None, **kwargs):
    return WalkStatesReader(_files(contents, **kwargs)).read(ROOT, PROJECT)


def _entry(reading, kind: WalkKind) -> WalkState:
    return reading.walks[list(WalkKind).index(kind)]


def _change_walk(**fields) -> dict:
    walk = {"chain_name": "change", "audits": {}, "ended": None, "pending": {}}
    walk.update(fields)
    return walk


def _queue(**fields) -> dict:
    queue = {"rows": [], "ended": None, "pending": {}}
    queue.update(fields)
    return queue


def _definition_walk(**fields) -> dict:
    walk = {"spine": ["PRD", "SRS", "NFDR"], "ended": None, "pending": None}
    walk.update(fields)
    return walk


def test_one_file_of_each_kind_gives_each_entrys_kind_path_case_steps_end_and_reason():
    reading = _read(
        {
            WALK_FILE: _change_walk(ended="sealed", ended_reason="sealed after the audit"),
            CHANGE_FILE: _change_walk(pending={"specs": {"step": "specs"}}),
            BUILD_IDEA_FILE: _queue(
                ended="handed-off", ended_reason="handed off — the next change is walking"
            ),
            PRODUCT_DOCS_FILE: _definition_walk(pending={"document": "SRS"}),
        }
    )

    assert reading.project == PROJECT
    assert reading.instance_root == ROOT
    assert [entry.kind for entry in reading.walks] == [
        WalkKind.WALK,
        WalkKind.CHANGE,
        WalkKind.BUILD_IDEA,
        WalkKind.PRODUCT_DOCS,
    ]
    assert [entry.state_file for entry in reading.walks] == [
        WALK_FILE,
        CHANGE_FILE,
        BUILD_IDEA_FILE,
        PRODUCT_DOCS_FILE,
    ]
    assert reading.walks[0] == WalkState(
        WalkKind.WALK, WALK_FILE, WalkCase.ENDED, "sealed", "sealed after the audit", ()
    )
    assert reading.walks[1] == WalkState(
        WalkKind.CHANGE,
        CHANGE_FILE,
        WalkCase.RUNNING,
        None,
        None,
        (PendingStep("specs", "specs"),),
    )
    assert reading.walks[2] == WalkState(
        WalkKind.BUILD_IDEA,
        BUILD_IDEA_FILE,
        WalkCase.ENDED,
        "handed-off",
        "handed off — the next change is walking",
        (),
    )
    assert reading.walks[3] == WalkState(
        WalkKind.PRODUCT_DOCS,
        PRODUCT_DOCS_FILE,
        WalkCase.RUNNING,
        None,
        None,
        (DocumentStep("SRS"),),
    )


def test_the_file_names_are_the_four_the_launchers_keep():
    assert list(STATE_FILE_NAMES) == list(WalkKind)
    assert STATE_FILE_NAMES[WalkKind.WALK] == "chain-walk-{project}-state.json"
    assert STATE_FILE_NAMES[WalkKind.CHANGE] == "chain-change-{project}-state.json"
    assert STATE_FILE_NAMES[WalkKind.BUILD_IDEA] == "build-idea-{project}-state.json"
    assert STATE_FILE_NAMES[WalkKind.PRODUCT_DOCS] == "chain-{project}-state.json"


def test_a_walk_with_no_end_and_an_empty_reason_gives_case_5_the_step_and_no_reason():
    walk = _change_walk(ended_reason="", pending={"specs": {"step": "specs"}})

    entry = _entry(_read({WALK_FILE: walk}), WalkKind.WALK)

    assert entry.case is WalkCase.RUNNING
    assert entry.steps == (PendingStep("specs", "specs"),)
    assert entry.end is None
    assert entry.reason is None


def test_a_running_build_idea_queue_gives_the_row_and_the_move_its_row_records():
    queue = _queue(
        rows=[
            {"number": 1, "move": "pick the seed"},
            {"number": 2, "move": "walk the next change"},
        ],
        pending={"2": {"launch": "x"}},
    )

    entry = _entry(_read({BUILD_IDEA_FILE: queue}), WalkKind.BUILD_IDEA)

    assert entry.case is WalkCase.RUNNING
    assert entry.steps == (QueueRowStep("2", "walk the next change"),)


def test_a_pending_build_idea_row_with_no_matching_row_gives_move_none():
    queue = _queue(rows=[{"number": 1, "move": "pick the seed"}], pending={"9": {}})

    entry = _entry(_read({BUILD_IDEA_FILE: queue}), WalkKind.BUILD_IDEA)

    assert entry.steps == (QueueRowStep("9", None),)


def test_a_build_idea_row_whose_move_is_not_a_string_gives_move_none():
    queue = _queue(rows=[{"number": 2, "move": 7}], pending={"2": {}})

    entry = _entry(_read({BUILD_IDEA_FILE: queue}), WalkKind.BUILD_IDEA)

    assert entry.steps == (QueueRowStep("2", None),)


def test_a_build_idea_pending_that_is_not_an_object_gives_no_steps():
    queue = _queue(rows=[{"number": 2, "move": "walk"}], pending=["2"])

    entry = _entry(_read({BUILD_IDEA_FILE: queue}), WalkKind.BUILD_IDEA)

    assert entry.case is WalkCase.RUNNING
    assert entry.steps == ()


def test_a_product_docs_pending_launch_gives_its_document():
    walk = _definition_walk(pending={"document": "SRS"}, current_document="PRD")

    entry = _entry(_read({PRODUCT_DOCS_FILE: walk}), WalkKind.PRODUCT_DOCS)

    assert entry.steps == (DocumentStep("SRS"),)


def test_a_product_docs_walk_with_no_pending_gives_the_current_document():
    walk = _definition_walk(pending=None, current_document="NFDR")

    entry = _entry(_read({PRODUCT_DOCS_FILE: walk}), WalkKind.PRODUCT_DOCS)

    assert entry.case is WalkCase.RUNNING
    assert entry.steps == (DocumentStep("NFDR"),)


def test_a_product_docs_walk_naming_neither_document_gives_no_steps():
    walk = _definition_walk(pending={"document": ""}, current_document="")

    entry = _entry(_read({PRODUCT_DOCS_FILE: walk}), WalkKind.PRODUCT_DOCS)

    assert entry.case is WalkCase.RUNNING
    assert entry.steps == ()


def test_a_product_docs_pending_that_is_not_an_object_falls_back_to_the_current_document():
    walk = _definition_walk(pending="SRS", current_document="NFDR")

    entry = _entry(_read({PRODUCT_DOCS_FILE: walk}), WalkKind.PRODUCT_DOCS)

    assert entry.steps == (DocumentStep("NFDR"),)


def test_a_change_file_holding_rows_only_is_case_3():
    entry = _entry(_read({CHANGE_FILE: {"rows": []}}), WalkKind.CHANGE)

    assert entry.case is WalkCase.NOT_A_WALK_OF_ITS_KIND
    assert entry.steps == ()
    assert entry.end is None


def test_a_file_that_is_not_json_is_case_2():
    entry = _entry(_read({CHANGE_FILE: "not json"}), WalkKind.CHANGE)

    assert entry.case is WalkCase.UNREADABLE
    assert entry.reason is None


def test_an_ended_walk_gives_case_4_its_end_and_its_reason_and_no_steps():
    walk = _change_walk(ended="halted", ended_reason="halted at design")

    entry = _entry(_read({CHANGE_FILE: walk}), WalkKind.CHANGE)

    assert entry == WalkState(
        WalkKind.CHANGE, CHANGE_FILE, WalkCase.ENDED, "halted", "halted at design", ()
    )


def test_an_end_recorded_as_an_empty_string_is_case_4_with_that_end():
    entry = _entry(_read({CHANGE_FILE: _change_walk(ended="")}), WalkKind.CHANGE)

    assert entry.case is WalkCase.ENDED
    assert entry.end == ""


def test_an_end_no_engine_records_today_is_passed_through():
    entry = _entry(_read({CHANGE_FILE: _change_walk(ended="parked-by-hand")}), WalkKind.CHANGE)

    assert entry.case is WalkCase.ENDED
    assert entry.end == "parked-by-hand"


def test_an_end_of_a_product_docs_walk_is_case_4_and_a_null_end_is_case_5():
    reading = _read({PRODUCT_DOCS_FILE: _definition_walk(ended="done")})
    ended = _entry(reading, WalkKind.PRODUCT_DOCS)
    open_walk = _entry(_read({PRODUCT_DOCS_FILE: _definition_walk()}), WalkKind.PRODUCT_DOCS)

    assert (ended.case, ended.end) == (WalkCase.ENDED, "done")
    assert (open_walk.case, open_walk.end) == (WalkCase.RUNNING, None)


def test_a_missing_file_is_case_1_for_all_four_with_absolute_paths():
    reading = _read()

    assert [entry.case for entry in reading.walks] == [WalkCase.NO_STATE_FILE] * 4
    assert all(entry.end is None and entry.reason is None for entry in reading.walks)
    assert all(entry.steps == () for entry in reading.walks)
    assert all(entry.state_file.is_absolute() for entry in reading.walks)


def test_a_project_name_holding_a_nul_gives_case_2_for_all_four():
    reading = _read(raises=ValueError("embedded null byte"))

    assert [entry.case for entry in reading.walks] == [WalkCase.UNREADABLE] * 4


def test_a_running_walk_with_a_non_empty_ended_reason_gives_that_reason():
    walk = _change_walk(ended_reason="waiting on the owner")

    entry = _entry(_read({WALK_FILE: walk}), WalkKind.WALK)

    assert entry.case is WalkCase.RUNNING
    assert entry.reason == "waiting on the owner"


def test_a_non_string_ended_reason_gives_none():
    entry = _entry(_read({WALK_FILE: _change_walk(ended_reason=5)}), WalkKind.WALK)

    assert entry.reason is None


def test_an_ended_walk_gives_no_steps_even_when_pending_holds_entries():
    walk = _change_walk(ended="sealed", pending={"specs": {"step": "specs"}})

    entry = _entry(_read({WALK_FILE: walk}), WalkKind.WALK)

    assert entry.steps == ()


def test_a_running_build_idea_queue_gives_one_step_per_pending_row_in_file_order():
    queue = _queue(
        rows=[
            {"number": 1, "move": "pick the seed"},
            {"number": 3, "move": "walk the change"},
        ],
        pending={"3": {}, "1": {}},
    )

    entry = _entry(_read({BUILD_IDEA_FILE: queue}), WalkKind.BUILD_IDEA)

    assert entry.steps == (
        QueueRowStep("3", "walk the change"),
        QueueRowStep("1", "pick the seed"),
    )


@pytest.mark.parametrize(
    ("path", "walk"),
    [
        (BUILD_IDEA_FILE, _queue(rows=[{"number": 2, "move": "m"}], ended="done", pending={"2": {}})),
        (PRODUCT_DOCS_FILE, _definition_walk(ended="done", pending={"document": "SRS"})),
    ],
    ids=["build-idea", "product-docs"],
)
def test_an_ended_queue_or_definition_walk_gives_no_steps_even_when_it_names_one(path, walk):
    reading = _read({path: walk})
    (entry,) = [entry for entry in reading.walks if entry.state_file == path]

    assert (entry.case, entry.end, entry.steps) == (WalkCase.ENDED, "done", ())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (WALK_FILE, {"rows": [], "ended_reason": "kept by another engine"}),
        (CHANGE_FILE, {"ended_reason": "kept by another engine"}),
        (BUILD_IDEA_FILE, {"spine": [], "ended_reason": "kept by another engine"}),
        (
            PRODUCT_DOCS_FILE,
            {"audits": {}, "spine": [], "ended_reason": "kept by another engine"},
        ),
    ],
    ids=["walk", "change", "build-idea", "product-docs"],
)
def test_a_file_that_is_not_a_walk_of_its_kind_still_gives_its_non_empty_reason(path, value):
    reading = _read({path: value})
    (entry,) = [entry for entry in reading.walks if entry.state_file == path]

    assert entry.case is WalkCase.NOT_A_WALK_OF_ITS_KIND
    assert entry.reason == "kept by another engine"
    assert (entry.end, entry.steps) == (None, ())


def test_the_product_docs_file_of_a_project_named_walk_x_read_as_the_walk_file_of_x_is_case_3():
    walk = _definition_walk(pending={"document": "SRS"})
    files = _files({LOGS / "chain-walk-x-state.json": walk})

    reading = WalkStatesReader(files).read(ROOT, "x")

    assert _entry(reading, WalkKind.WALK).case is WalkCase.NOT_A_WALK_OF_ITS_KIND


def test_a_build_idea_file_holding_a_definition_walk_is_case_3():
    entry = _entry(_read({BUILD_IDEA_FILE: _definition_walk()}), WalkKind.BUILD_IDEA)

    assert entry.case is WalkCase.NOT_A_WALK_OF_ITS_KIND


@pytest.mark.parametrize(
    "value",
    [{"rows": [], "spine": []}, {"audits": {}, "spine": []}, {"ended": None}, []],
    ids=["rows", "audits", "no spine", "not an object"],
)
def test_a_product_docs_file_that_is_not_a_definition_walk_is_case_3(value):
    entry = _entry(_read({PRODUCT_DOCS_FILE: value}), WalkKind.PRODUCT_DOCS)

    assert entry.case is WalkCase.NOT_A_WALK_OF_ITS_KIND


CHANGE_FIXTURES = {
    "missing": None,
    "unreadable": "not json",
    "rows": {"rows": [], "audits": {}},
    "no audits": {"ended": None},
    "ended": _change_walk(ended="sealed"),
    "nothing pending": _change_walk(),
    "running": _change_walk(
        pending={"audit-a": {"step": "audit"}, "audit-b": {"step": "audit"}}
    ),
}

AGREEMENT = {
    ChangeStatus.NO_STATE_FILE: WalkCase.NO_STATE_FILE,
    ChangeStatus.UNREADABLE: WalkCase.UNREADABLE,
    ChangeStatus.NOT_A_CHANGE_WALK: WalkCase.NOT_A_WALK_OF_ITS_KIND,
    ChangeStatus.ENDED: WalkCase.ENDED,
    ChangeStatus.RUNNING: WalkCase.RUNNING,
    ChangeStatus.NOTHING_PENDING: WalkCase.RUNNING,
}


@pytest.mark.parametrize("fixture", CHANGE_FIXTURES.values(), ids=CHANGE_FIXTURES.keys())
def test_the_change_entry_agrees_with_read_change_step_for_every_change_file_fixture(fixture):
    contents = {} if fixture is None else {CHANGE_FILE: fixture}
    files = _files(contents)

    entry = _entry(WalkStatesReader(files).read(ROOT, PROJECT), WalkKind.CHANGE)
    change = ChangeStepReader(files).read(ROOT, PROJECT)

    assert entry.case is AGREEMENT[change.status]
    assert entry.steps == change.steps
    if change.status is ChangeStatus.NOTHING_PENDING:
        assert entry.steps == ()

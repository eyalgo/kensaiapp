"""Tests for change_step_reading across the two files a change walk is kept in: the change
launcher's chain-change file and the walk launcher's chain-walk file. A change the walk carries
records its steps in the walk's file alone, so a reading of the change file only answers
no-state-file for a change that is mid-implementation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from kensai_mcp.domain.journey.change_step_reading import (
    ChangeStatus,
    ChangeStepReader,
    PendingStep,
)
from kensai_mcp.ports.journey import ChangeStateFiles

ROOT = Path("/some/instance")
PROJECT = "widgets"
LOGS = ROOT / "system" / "logs"
CHANGE_FILE = LOGS / "chain-change-widgets-state.json"
WALK_FILE = LOGS / "chain-walk-widgets-state.json"


class _Files(ChangeStateFiles):
    """A fake of the port holding the text of each file it has; any other file is missing."""

    def __init__(self, texts: dict[Path, str]) -> None:
        self._texts = texts

    def read_text(self, path: Path) -> str:
        if path not in self._texts:
            raise FileNotFoundError(path)
        return self._texts[path]


def _walk(chain: str, **fields) -> str:
    walk = {"chain_name": chain, "audits": {}, "ended": None, "pending": {}, "key": "the-change"}
    walk.update(fields)
    return json.dumps(walk)


def _running(chain: str, step: str, **fields) -> str:
    return _walk(chain, pending={step: {"step": step}}, **fields)


def _read(texts: dict[Path, str]):
    return ChangeStepReader(_Files(texts)).read(ROOT, PROJECT)


def test_a_change_the_walk_carries_is_read_from_the_walks_file():
    reading = _read({WALK_FILE: _running("walk", "implementation")})
    assert reading.status is ChangeStatus.RUNNING
    assert reading.steps == (PendingStep("implementation", "implementation"),)
    assert reading.state_file == WALK_FILE


def test_the_reading_names_the_change_it_read():
    reading = _read({WALK_FILE: _running("walk", "implementation", key="2026-11-26_x")})
    assert reading.change == "2026-11-26_x"


def test_a_walk_between_two_launches_is_nothing_pending_from_the_walks_file():
    reading = _read({WALK_FILE: _walk("walk")})
    assert (reading.status, reading.state_file) == (ChangeStatus.NOTHING_PENDING, WALK_FILE)


def test_a_running_walk_wins_over_an_ended_change_walk():
    reading = _read(
        {
            CHANGE_FILE: _walk("change", ended="sealed", key="old"),
            WALK_FILE: _running("walk", "specs", key="new"),
        }
    )
    assert (reading.status, reading.state_file, reading.change) == (
        ChangeStatus.RUNNING,
        WALK_FILE,
        "new",
    )


def test_a_running_change_walk_wins_over_an_ended_walk():
    reading = _read(
        {
            CHANGE_FILE: _running("change", "design"),
            WALK_FILE: _walk("walk", ended="stopped"),
        }
    )
    assert (reading.status, reading.state_file) == (ChangeStatus.RUNNING, CHANGE_FILE)


def test_when_both_run_and_neither_records_a_start_the_change_file_is_read():
    reading = _read(
        {CHANGE_FILE: _running("change", "design"), WALK_FILE: _running("walk", "specs")}
    )
    assert reading.state_file == CHANGE_FILE


@pytest.mark.parametrize(
    ("change_started", "walk_started", "expected"),
    [
        ("2026-11-04T10:00:00+00:00", "2026-11-04T20:00:00+00:00", WALK_FILE),
        ("2026-11-05T10:00:00+00:00", "2026-11-04T20:00:00+00:00", CHANGE_FILE),
        ("2026-11-04T10:00:00+00:00", "2026-11-04T10:00:00+00:00", CHANGE_FILE),
        (None, "2026-11-04T20:00:00+00:00", CHANGE_FILE),
    ],
)
def test_when_both_ended_the_one_started_last_is_read(change_started, walk_started, expected):
    change = {"started_at": change_started} if change_started else {}
    reading = _read(
        {
            CHANGE_FILE: _walk("change", ended="sealed", **change),
            WALK_FILE: _walk("walk", ended="stopped", started_at=walk_started),
        }
    )
    assert (reading.status, reading.state_file) == (ChangeStatus.ENDED, expected)


def test_an_ended_walk_is_read_when_the_change_file_is_missing():
    reading = _read({WALK_FILE: _walk("walk", ended="stopped")})
    assert (reading.status, reading.state_file) == (ChangeStatus.ENDED, WALK_FILE)


def test_with_neither_file_the_change_file_is_named_as_missing():
    reading = _read({})
    assert (reading.status, reading.state_file, reading.change) == (
        ChangeStatus.NO_STATE_FILE,
        CHANGE_FILE,
        None,
    )


def test_a_missing_change_file_gives_way_to_an_unreadable_walk_file():
    reading = _read({WALK_FILE: "not json"})
    assert (reading.status, reading.state_file) == (ChangeStatus.UNREADABLE, WALK_FILE)


def test_an_unreadable_change_file_is_reported_over_a_walk_file_holding_no_change_walk():
    reading = _read({CHANGE_FILE: "not json", WALK_FILE: "[]"})
    assert (reading.status, reading.state_file) == (ChangeStatus.UNREADABLE, CHANGE_FILE)


def test_a_change_walk_wins_over_an_unreadable_other_file():
    reading = _read({CHANGE_FILE: "not json", WALK_FILE: _walk("walk", ended="stopped")})
    assert (reading.status, reading.state_file) == (ChangeStatus.ENDED, WALK_FILE)


def test_a_key_that_is_not_a_string_names_no_change():
    reading = _read({WALK_FILE: _running("walk", "specs", key=7)})
    assert reading.change is None


def test_a_running_walk_wins_over_a_stale_change_walk_between_launches():
    reading = _read(
        {
            CHANGE_FILE: _walk("change", key="old", started_at="2026-11-01T10:00:00+00:00"),
            WALK_FILE: _running("walk", "implementation", key="new"),
        }
    )
    assert (reading.status, reading.state_file, reading.change) == (
        ChangeStatus.RUNNING,
        WALK_FILE,
        "new",
    )


def test_a_running_change_walk_wins_over_a_walk_between_launches():
    reading = _read({CHANGE_FILE: _running("change", "design"), WALK_FILE: _walk("walk")})
    assert (reading.status, reading.state_file) == (ChangeStatus.RUNNING, CHANGE_FILE)


@pytest.mark.parametrize(
    ("change_started", "walk_started", "expected"),
    [
        ("2026-11-04T10:00:00+00:00", "2026-11-04T20:00:00+00:00", WALK_FILE),
        ("2026-11-05T10:00:00+00:00", "2026-11-04T20:00:00+00:00", CHANGE_FILE),
        (None, "2026-11-04T20:00:00+00:00", CHANGE_FILE),
    ],
)
def test_when_both_run_the_one_started_last_is_read(change_started, walk_started, expected):
    change = {"started_at": change_started} if change_started else {}
    reading = _read(
        {
            CHANGE_FILE: _running("change", "design", **change),
            WALK_FILE: _running("walk", "specs", started_at=walk_started),
        }
    )
    assert reading.state_file == expected


def test_when_both_are_between_launches_the_one_started_last_is_read():
    reading = _read(
        {
            CHANGE_FILE: _walk("change", started_at="2026-11-04T10:00:00+00:00"),
            WALK_FILE: _walk("walk", started_at="2026-11-04T20:00:00+00:00"),
        }
    )
    assert (reading.status, reading.state_file) == (ChangeStatus.NOTHING_PENDING, WALK_FILE)


def test_a_walk_between_launches_that_started_later_wins_over_an_older_running_one():
    # A change launcher's run that died mid-step leaves its walk running with no end; the walk the
    # walk launcher started after it is the one being worked now.
    reading = _read(
        {
            CHANGE_FILE: _running(
                "change", "design", key="old", started_at="2026-11-01T10:00:00+00:00"
            ),
            WALK_FILE: _walk("walk", key="new", started_at="2026-11-04T10:00:00+00:00"),
        }
    )
    assert (reading.status, reading.state_file, reading.change) == (
        ChangeStatus.NOTHING_PENDING,
        WALK_FILE,
        "new",
    )


def test_an_ended_walk_never_wins_over_one_with_no_end_however_late_it_started():
    reading = _read(
        {
            CHANGE_FILE: _walk("change", started_at="2026-11-01T10:00:00+00:00"),
            WALK_FILE: _walk("walk", ended="sealed", started_at="2026-11-04T10:00:00+00:00"),
        }
    )
    assert (reading.status, reading.state_file) == (ChangeStatus.NOTHING_PENDING, CHANGE_FILE)


def test_an_empty_start_counts_as_none():
    reading = _read(
        {
            CHANGE_FILE: _walk("change", ended="sealed", started_at=""),
            WALK_FILE: _walk("walk", ended="stopped", started_at="2026-11-04T10:00:00+00:00"),
        }
    )
    assert reading.state_file == CHANGE_FILE

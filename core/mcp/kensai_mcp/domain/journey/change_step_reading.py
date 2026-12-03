"""Read the steps one project's change walk is waiting on, from the chain's state files, as data.

A change walk is kept in one of two files in system/logs/ of an instance root, where <project> is
the project's name: chain-change-<project>-state.json, which the change launcher keeps, and
chain-walk-<project>-state.json, which the walk launcher keeps for the change it carries. Both
hold a walk of the same engine. Given an instance root and a project, this module reads both and
returns the steps the change walk is waiting on, with a status that names the case it met, the
file it was read from and the change that walk carries. It only reads, and it keeps nothing
between readings, so each reading is of the files as they stand then.

Which file the reading is from:

- A file holding a change walk with no end: running, or nothing-pending between two launches.
  When both do, the one whose "started_at" is the later. When that cannot be told, a running walk
  wins over one between launches, and the change launcher's file wins a tie.
- Otherwise a file holding an ended change walk. When both do, the one whose "started_at" is the
  later, and the change launcher's when that cannot be told.
- Otherwise the change launcher's file, with the case it met, unless that file is not there: then
  the walk launcher's, with its case.

"started_at" cannot be told when the two are equal or either file records none, an empty string
included. The start decides before the case does, so a walk a launch left with no end, such as one
whose run died mid-step, does not hide a walk started after it.

The change is the walk's "key" when it is a string, and none otherwise.

The rules each file is read by, in this order:

- A file that is not there gives no-state-file.
- A file that cannot be read, is not UTF-8 or does not hold JSON gives unreadable. So does a file
  holding JSON nested deeper than the parser can read, and so does a project name that no path can
  hold, such as one with a NUL character in it.
- JSON that is not an object gives not-a-change-walk. So does an object holding a "rows" key, and
  so does an object holding no "audits" key. "rows" marks a build-idea walk and "audits" a change
  walk, and the keys are tested in that order, which is the order chain_board.py tests them in.
  The file's name decides nothing, because a definition walk for a project whose name begins
  "change-" has a name of the same form.
- An "ended" that is present and not null gives ended, whatever its value, an empty string
  included.
- A "pending" that is not an object, or that is empty, gives nothing-pending. The walk has no end
  and waits on no step, as between two launches.
- Otherwise the reading is running, with one step per "pending" key, in the order the file holds
  the keys. A step's name is the entry's "step" when the entry is an object whose "step" is a
  non-empty string, and the key otherwise. The key is kept beside the name as the step's run, so
  the runs of one step, such as an audit of each skill, are told apart.

The reading is two public functions, composed. The first reads and parses the file and meets the
first two rules. The second applies the rest to what was parsed. Both are public so that
walk_states_reading.py reads the walk and change files by the same rules, and read_walk_states and
read_change_step cannot disagree on a change walk.

A walk the file shows as running may have no launch left alive. This module reads the file alone,
and it does not check.

The module reaches the disk only through the one collaborator handed to it, so a test can hand it a
fake. It uses Python's standard library alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai_mcp.ports.journey import ChangeStateFiles

STATE_FILE_NAME = "chain-change-{project}-state.json"
WALK_STATE_FILE_NAME = "chain-walk-{project}-state.json"


class ChangeStatus(str, Enum):
    """The case a reading met; only RUNNING comes with steps."""

    RUNNING = "running"
    NO_STATE_FILE = "no-state-file"
    UNREADABLE = "unreadable"
    NOT_A_CHANGE_WALK = "not-a-change-walk"
    ENDED = "ended"
    NOTHING_PENDING = "nothing-pending"


@dataclass(frozen=True)
class PendingStep:
    step: str
    run: str


@dataclass(frozen=True)
class ChangeStepReading:
    project: str
    instance_root: Path
    state_file: Path
    status: ChangeStatus
    steps: tuple[PendingStep, ...]
    change: str | None = None


@dataclass(frozen=True)
class LoadedState:
    """What reading one state file gave: a failure, or the parsed value with no failure."""

    failure: ChangeStatus | None
    value: object


def load_state(files: ChangeStateFiles, state_file: Path) -> LoadedState:
    """Read and parse one state file. A file that is missing or unreadable is a failure."""
    try:
        value = json.loads(files.read_text(state_file))
    except FileNotFoundError:
        return LoadedState(ChangeStatus.NO_STATE_FILE, None)
    except (OSError, ValueError, RecursionError):
        # ValueError covers a JSONDecodeError, a UnicodeDecodeError and a path's NUL refusal.
        # RecursionError is the parser's answer to a file nested deeper than it can read.
        return LoadedState(ChangeStatus.UNREADABLE, None)
    return LoadedState(None, value)


def change_walk_status(walk: object) -> tuple[ChangeStatus, tuple[PendingStep, ...]]:
    """The case a parsed value is in as a change walk, with the steps it waits on."""
    if not isinstance(walk, dict) or "rows" in walk or "audits" not in walk:
        return ChangeStatus.NOT_A_CHANGE_WALK, ()
    if walk.get("ended") is not None:
        return ChangeStatus.ENDED, ()
    pending = walk.get("pending")
    if not isinstance(pending, dict) or not pending:
        return ChangeStatus.NOTHING_PENDING, ()
    steps = tuple(PendingStep(_step_name(run, entry), run) for run, entry in pending.items())
    return ChangeStatus.RUNNING, steps


class ChangeStepReader:
    """Reads a project's change-walk state file through the port it is handed."""

    def __init__(self, files: ChangeStateFiles) -> None:
        self._files = files

    def read(self, instance_root: Path, project: str) -> ChangeStepReading:
        """The reading of the files as they stand now. It raises nothing for any file or failure."""
        logs = instance_root / "system" / "logs"
        change, walk = (
            self._read_one(project, instance_root, logs / name.format(project=project))
            for name in (STATE_FILE_NAME, WALK_STATE_FILE_NAME)
        )
        return _chosen(change, walk)

    def _read_one(self, project: str, instance_root: Path, state_file: Path) -> _OneFile:
        loaded = load_state(self._files, state_file)
        if loaded.failure is not None:
            reading = ChangeStepReading(project, instance_root, state_file, loaded.failure, ())
            return _OneFile(reading, None)
        status, steps = change_walk_status(loaded.value)
        value = loaded.value if isinstance(loaded.value, dict) else {}
        key = value.get("key")
        started = value.get("started_at")
        reading = ChangeStepReading(
            project,
            instance_root,
            state_file,
            status,
            steps,
            key if isinstance(key, str) and status is not ChangeStatus.NOT_A_CHANGE_WALK else None,
        )
        return _OneFile(reading, started if isinstance(started, str) and started else None)


@dataclass(frozen=True)
class _OneFile:
    """One file's reading, with the walk's start as the file records it, for the choice."""

    reading: ChangeStepReading
    started_at: str | None


_RUNNING_FIRST = (ChangeStatus.RUNNING, ChangeStatus.NOTHING_PENDING)


def _chosen(change: _OneFile, walk: _OneFile) -> ChangeStepReading:
    """The one reading of the two files, by the choice the module's docstring states."""
    for cases in (_RUNNING_FIRST, (ChangeStatus.ENDED,)):
        holding = [one for one in (change, walk) if one.reading.status in cases]
        if len(holding) == 2:
            later = _started_later(change, walk)
            if later is not None:
                return later.reading
            return min(holding, key=lambda one: cases.index(one.reading.status)).reading
        if holding:
            return holding[0].reading
    if change.reading.status is ChangeStatus.NO_STATE_FILE:
        walk_found = walk.reading.status is not ChangeStatus.NO_STATE_FILE
        return walk.reading if walk_found else change.reading
    return change.reading


def _started_later(change: _OneFile, walk: _OneFile) -> _OneFile | None:
    """The file whose walk started later, or None when that cannot be told."""
    if change.started_at is None or walk.started_at is None or change.started_at == walk.started_at:
        return None
    return walk if walk.started_at > change.started_at else change


def _step_name(run: str, entry: object) -> str:
    """The step the entry records, or the run's key when the entry records none."""
    recorded = entry.get("step") if isinstance(entry, dict) else None
    return recorded if isinstance(recorded, str) and recorded else run

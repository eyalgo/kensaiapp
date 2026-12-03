"""Read where each of one project's four walks stands, from the launchers' state files, as data.

Given an instance root and a project, this module reads four files in system/logs/ in that root,
where <project> is the project's name, and returns one entry for each, in this order:

- walk: chain-walk-<project>-state.json, which the walk launcher keeps;
- change: chain-change-<project>-state.json, which the change launcher keeps;
- build-idea: build-idea-<project>-state.json, which the build-idea launcher keeps;
- product-docs: chain-<project>-state.json, which the product-docs launcher keeps, and the
  prd-and-finish-line launcher too.

Each entry gives the file's path, a case, the walk's end, its reason and the steps it is on. The
module only reads, and it keeps nothing between readings, so each reading is of the files as they
stand then.

The rules it applies:

- A file that is not there gives no-state-file. A file that cannot be read, is not UTF-8 or does
  not hold JSON gives unreadable, and so does a project name that no path can hold. Both are read
  the way change_step_reading.py reads them.
- Which kind of walk a file holds is read from what it holds, never from its name, because the
  names overlap: the product-docs file of a project named walk-x has the name of the walk file of
  a project named x. The walk and change files hold a walk of their kind when
  change_step_reading.py reads a change walk there. The build-idea file holds one when it holds an
  object with a "rows" key. The product-docs file holds one when it holds an object with a "spine"
  key and neither a "rows" nor an "audits" key. The keys are tested in that order, which is the
  order chain_board.py tests them in. A file holding anything else gives not-a-walk-of-its-kind.
- A walk of its kind gives ended when its "ended" is present and not null, whatever its value, an
  empty string included, and running otherwise. The end is passed on as the file records it, and
  nothing here decides what an end means.
- A running walk gives its steps in the order the file holds them, and none when it waits on no
  step, as between two launches. A step of the walk or the change walk is the one
  change_step_reading.py reads, with a name and a run. A step of the build-idea queue is one row it
  waits on, with the row's number and the move the queue's row of that number records, or no move
  when that row records none. The product-docs walk has one step, the document its pending launch
  is writing, else the document the file records as current, and none when the file names neither.
  Every other case gives no step.
- The reason is the file's "ended_reason" when it is a string that is not empty, whatever the case,
  and none otherwise.

A walk the file shows as running may have no launch left alive. This module reads the files alone,
and it does not check.

The module reaches the disk only through the one collaborator handed to it, so a test can hand it a
fake. It uses Python's standard library alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai_mcp.domain.journey import change_step_reading
from kensai_mcp.domain.journey.change_step_reading import ChangeStatus, PendingStep
from kensai_mcp.ports.journey import ChangeStateFiles


class WalkKind(str, Enum):
    """The four kinds of walk, in the order a reading lists them."""

    WALK = "walk"
    CHANGE = "change"
    BUILD_IDEA = "build-idea"
    PRODUCT_DOCS = "product-docs"


STATE_FILE_NAMES: dict[WalkKind, str] = {
    WalkKind.WALK: "chain-walk-{project}-state.json",
    WalkKind.CHANGE: change_step_reading.STATE_FILE_NAME,
    WalkKind.BUILD_IDEA: "build-idea-{project}-state.json",
    WalkKind.PRODUCT_DOCS: "chain-{project}-state.json",
}


class WalkCase(str, Enum):
    """The case a state file is in; only RUNNING comes with steps and only ENDED with an end."""

    NO_STATE_FILE = "no-state-file"
    UNREADABLE = "unreadable"
    NOT_A_WALK_OF_ITS_KIND = "not-a-walk-of-its-kind"
    ENDED = "ended"
    RUNNING = "running"


@dataclass(frozen=True)
class QueueRowStep:
    """A row the build-idea queue waits on, with the move its row records."""

    row: str
    move: str | None


@dataclass(frozen=True)
class DocumentStep:
    """The spine document a product-docs walk is on."""

    document: str


Step = PendingStep | QueueRowStep | DocumentStep


@dataclass(frozen=True)
class WalkState:
    kind: WalkKind
    state_file: Path
    case: WalkCase
    end: object
    reason: str | None
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class WalkStatesReading:
    project: str
    instance_root: Path
    walks: tuple[WalkState, ...]


_FAILURE_CASES = {
    ChangeStatus.NO_STATE_FILE: WalkCase.NO_STATE_FILE,
    ChangeStatus.UNREADABLE: WalkCase.UNREADABLE,
}


class WalkStatesReader:
    """Reads a project's four state files through the port it is handed."""

    def __init__(self, files: ChangeStateFiles) -> None:
        self._files = files

    def read(self, instance_root: Path, project: str) -> WalkStatesReading:
        """The four entries as the files stand now. It raises nothing for any file or failure."""
        logs = instance_root / "system" / "logs"
        walks = tuple(
            self._entry(kind, logs / name.format(project=project))
            for kind, name in STATE_FILE_NAMES.items()
        )
        return WalkStatesReading(project, instance_root, walks)

    def _entry(self, kind: WalkKind, state_file: Path) -> WalkState:
        loaded = change_step_reading.load_state(self._files, state_file)
        if loaded.failure is not None:
            return WalkState(kind, state_file, _FAILURE_CASES[loaded.failure], None, None, ())
        value = loaded.value
        reason = _reason(value)
        if kind in (WalkKind.WALK, WalkKind.CHANGE):
            return _change_walk_entry(kind, state_file, value, reason)
        if not _is_walk_of_kind(kind, value):
            return WalkState(kind, state_file, WalkCase.NOT_A_WALK_OF_ITS_KIND, None, reason, ())
        assert isinstance(value, dict)
        if value.get("ended") is not None:
            return WalkState(kind, state_file, WalkCase.ENDED, value["ended"], reason, ())
        steps = _queue_steps(value) if kind is WalkKind.BUILD_IDEA else _document_steps(value)
        return WalkState(kind, state_file, WalkCase.RUNNING, None, reason, steps)


def _change_walk_entry(
    kind: WalkKind, state_file: Path, value: object, reason: str | None
) -> WalkState:
    """The entry of a walk or change file, by the rules `read_change_step` reads a change walk."""
    status, steps = change_step_reading.change_walk_status(value)
    if status is ChangeStatus.NOT_A_CHANGE_WALK:
        return WalkState(kind, state_file, WalkCase.NOT_A_WALK_OF_ITS_KIND, None, reason, ())
    if status is ChangeStatus.ENDED:
        assert isinstance(value, dict)
        return WalkState(kind, state_file, WalkCase.ENDED, value["ended"], reason, ())
    return WalkState(kind, state_file, WalkCase.RUNNING, None, reason, steps)


def _is_walk_of_kind(kind: WalkKind, value: object) -> bool:
    """Whether the parsed value is a walk of the build-idea or the product-docs engine."""
    if not isinstance(value, dict):
        return False
    if kind is WalkKind.BUILD_IDEA:
        return "rows" in value
    return "rows" not in value and "audits" not in value and "spine" in value


def _reason(value: object) -> str | None:
    """The file's "ended_reason" when it is a non-empty string, as written."""
    reason = value.get("ended_reason") if isinstance(value, dict) else None
    return reason if isinstance(reason, str) and reason else None


def _queue_steps(queue: dict) -> tuple[QueueRowStep, ...]:
    """One step for each row the queue waits on, with the move its row records."""
    pending = queue.get("pending")
    if not isinstance(pending, dict):
        return ()
    rows = queue.get("rows")
    rows = rows if isinstance(rows, list) else []
    return tuple(QueueRowStep(row, _row_move(rows, row)) for row in pending)


def _row_move(rows: list, number: str) -> str | None:
    """The "move" string of the first row numbered `number`, or None when it records none."""
    for row in rows:
        if isinstance(row, dict) and "number" in row and str(row["number"]) == number:
            move = row.get("move")
            return move if isinstance(move, str) else None
    return None


def _document_steps(walk: dict) -> tuple[DocumentStep, ...]:
    """The document the pending launch is writing, else the current one, else none."""
    pending = walk.get("pending")
    for recorded in (
        pending.get("document") if isinstance(pending, dict) else None,
        walk.get("current_document"),
    ):
        if isinstance(recorded, str) and recorded:
            return (DocumentStep(recorded),)
    return ()

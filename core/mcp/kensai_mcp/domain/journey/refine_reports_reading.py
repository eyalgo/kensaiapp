"""Find one project's latest refine report and read the next moves it names, as data.

Given an instance root and a project, this module finds the project's refine reports, picks the
latest of them, and returns its path, its kind, when it was written, whether it could be read, and
the rows of its "## Next moves" table. It only reads, and it keeps nothing between readings, so
each reading is of the files and the history as they stand then.

The rules it applies:

- A shukuba-refine report is a file whose name ends _report.md, directly in a seed folder. A seed
  folder is a folder holding a seed.md that sits directly in the project's journey/nemawashi/,
  other than trail/, unpicked/ and drop/, or directly in its journey/nemawashi/trail/. A seed set
  down in unpicked/ or dropped in drop/ therefore holds no report here.
- A nemawashi-refine report is a file whose name ends _report.md, directly in the project's
  docs/nemawashi-refine/.
- No other file is a report, a _recommendations.md file among them.
- A report is written at the author time of the earliest commit, in the history of those two
  folders, that holds the report's content. Moving a report keeps its content, so a move never
  makes it later. A fresh clone carries the same history, so it gives the same answer as the
  checkout the reports were written in. The file's modification time and the date in its text are
  not read: a clone resets the first, and the second is a day, which cannot order two reports
  written on the same day.
- The latest report is the one written last. A report whose content is in no commit, because it is
  not yet committed or could not be read, is later than every report that has a time. Between two
  reports that cannot be told apart, at the same time or both with none, the nemawashi-refine
  report is the latest, and then the one whose path sorts last. When the history cannot be read, no
  report has a time, and that rule alone decides.
- The rows come from the latest report alone. They are the rows of the first table under its
  "## Next moves" heading, before the next heading that begins "## ", in table order, with the
  header row and the line of dashes under it left out. Each row gives its cells under #, Move,
  Whose, Command, After and From as the report writes them, with the spaces at their two ends
  removed, and none for a cell the row does not have. A section with no table, a report with no
  such section, and a report that could not be read give no rows.
- The history is read only when at least one report was found.

Two limits are accepted. A shallow clone holds no history before its boundary, so its reports take
the time of the boundary commit. A report whose committed text has Windows line endings matches no
commit, and counts as not yet committed.

The module reaches the disk and runs git only through the two collaborators handed to it, so a test
can hand it fakes. It uses Python's standard library alone.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai_mcp.domain.journey.launcher_call import LauncherProcess
from kensai_mcp.ports.journey import JourneyFiles

_REPORT_SUFFIX = "_report.md"
_SEED_FILE = "seed.md"
_NOT_SEED_FOLDERS = frozenset({"trail", "unpicked", "drop"})
_NEXT_MOVES_HEADING = re.compile(r"^## Next moves\s*$")
_SEPARATOR_CELL = re.compile(r":?-+:?")
_ALL_ZERO_ID = re.compile(r"0+")
_SHA_256_ID_LENGTH = 64


class ReportKind(str, Enum):
    SHUKUBA_REFINE = "shukuba-refine"
    NEMAWASHI_REFINE = "nemawashi-refine"


@dataclass(frozen=True)
class NextMove:
    """One row of a report's next-moves table; a cell is None when the row has no such cell."""

    number: str | None
    move: str | None
    whose: str | None
    command: str | None
    after: str | None
    source: str | None


@dataclass(frozen=True)
class RefineReport:
    """The latest report: where it is, when it was written (POSIX seconds), and its rows."""

    path: Path
    kind: ReportKind
    written_at: int | None
    readable: bool
    next_moves: tuple[NextMove, ...]


@dataclass(frozen=True)
class _Candidate:
    path: Path
    kind: ReportKind
    text: str | None


class RefineReportReader:
    """Finds a project's latest refine report through the two ports it is handed."""

    def __init__(self, files: JourneyFiles, history: LauncherProcess) -> None:
        self._files = files
        self._history = history

    def latest(self, instance_root: Path, project: str) -> RefineReport | None:
        """The project's latest report, or None. It raises nothing for any file or failure."""
        candidates = self._candidates(instance_root, project)
        if not candidates:
            return None
        times = self._first_commit_times(instance_root, project)
        timed = [(candidate, _written_at(candidate, times)) for candidate in candidates]
        candidate, written_at = max(timed, key=lambda pair: _rank(*pair))
        moves = _next_moves(candidate.text) if candidate.text is not None else ()
        return RefineReport(
            candidate.path, candidate.kind, written_at, candidate.text is not None, moves
        )

    def _candidates(self, instance_root: Path, project: str) -> list[_Candidate]:
        project_root = instance_root / "system" / "projects" / project
        seedbed = project_root / "journey" / "nemawashi"
        seed_folders = [
            seedbed / name
            for name in self._names(seedbed)
            if name not in _NOT_SEED_FOLDERS and self._is_seed(seedbed / name)
        ] + [
            seedbed / "trail" / name
            for name in self._names(seedbed / "trail")
            if self._is_seed(seedbed / "trail" / name)
        ]
        found = [
            (path, ReportKind.SHUKUBA_REFINE)
            for folder in seed_folders
            for path in self._reports_in(folder)
        ] + [
            (path, ReportKind.NEMAWASHI_REFINE)
            for path in self._reports_in(project_root / "docs" / "nemawashi-refine")
        ]
        return [_Candidate(path, kind, self._text(path)) for path, kind in found]

    def _names(self, directory: Path) -> list[str]:
        try:
            return sorted(self._files.names(directory))
        except OSError:
            return []

    def _is_seed(self, folder: Path) -> bool:
        return self._files.is_dir(folder) and self._files.is_file(folder / _SEED_FILE)

    def _reports_in(self, folder: Path) -> list[Path]:
        return [
            folder / name
            for name in self._names(folder)
            if name.endswith(_REPORT_SUFFIX) and self._files.is_file(folder / name)
        ]

    def _text(self, path: Path) -> str | None:
        """The report's text, or None when it cannot be read or is not UTF-8."""
        try:
            return self._files.read_text(path)
        except (OSError, ValueError):
            return None

    def _first_commit_times(self, instance_root: Path, project: str) -> dict[str, int]:
        """The author time of the oldest commit holding each blob; empty when git gives no log."""
        ending = self._history.run(_history_argv(project), cwd=instance_root)
        if ending.exit_status != 0 or ending.launch_error is not None:
            return {}
        times: dict[str, int] = {}
        author_time: int | None = None
        for line in ending.stdout.splitlines():
            if line.startswith("@") and line[1:].isdigit():
                author_time = int(line[1:])
            elif line.startswith(":") and author_time is not None:
                fields = line.split()
                new_id = fields[3] if len(fields) > 3 else ""
                if new_id and not _ALL_ZERO_ID.fullmatch(new_id):
                    times[new_id] = min(author_time, times.get(new_id, author_time))
        return times


def _history_argv(project: str) -> tuple[str, ...]:
    return (
        "git",
        "--no-optional-locks",
        "-c",
        "log.showSignature=false",
        "log",
        "--no-renames",
        "--raw",
        "--no-abbrev",
        "--format=@%at",
        "--",
        f"system/projects/{project}/journey/nemawashi",
        f"system/projects/{project}/docs/nemawashi-refine",
    )


def _blob_id(text: str, algorithm: str) -> str:
    """Git's id of a blob holding the text: the hash of `blob <length>`, a NUL and the bytes."""
    data = text.encode("utf-8")
    return hashlib.new(algorithm, b"blob %d\0" % len(data) + data).hexdigest()


def _written_at(candidate: _Candidate, times: dict[str, int]) -> int | None:
    if candidate.text is None:
        return None
    wide = any(len(blob) == _SHA_256_ID_LENGTH for blob in times)
    return times.get(_blob_id(candidate.text, "sha256" if wide else "sha1"))


def _rank(candidate: _Candidate, written_at: int | None) -> tuple[bool, int, bool, str]:
    """The key the latest report is the maximum of: untimed after timed, then time, then kind."""
    return (
        written_at is None,
        written_at or 0,
        candidate.kind is ReportKind.NEMAWASHI_REFINE,
        str(candidate.path),
    )


def _cells(line: str) -> list[str]:
    """The cells of one table line, split the way the queue's reporters split a row."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _next_moves(text: str) -> tuple[NextMove, ...]:
    """The rows of the first table in the text's "## Next moves" section."""
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if _NEXT_MOVES_HEADING.match(line)]
    if not starts:
        return ()
    section: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if line.startswith("## "):
            break
        section.append(line)
    table = _first_table(section)
    if not table:
        return ()
    columns: dict[str, int] = {}
    for index, name in enumerate(_cells(table[0])):
        columns.setdefault(name.lower(), index)
    body = table[1:]
    if body and all(_SEPARATOR_CELL.fullmatch(cell) for cell in _cells(body[0])):
        body = body[1:]
    return tuple(_next_move(_cells(line), columns) for line in body)


def _first_table(section: list[str]) -> list[str]:
    """The first run of consecutive lines that begin with a pipe."""
    table: list[str] = []
    for line in section:
        if line.strip().startswith("|"):
            table.append(line)
        elif table:
            break
    return table


def _next_move(cells: list[str], columns: dict[str, int]) -> NextMove:
    def cell(name: str) -> str | None:
        index = columns.get(name)
        return cells[index] if index is not None and index < len(cells) else None

    return NextMove(
        cell("#"), cell("move"), cell("whose"), cell("command"), cell("after"), cell("from")
    )

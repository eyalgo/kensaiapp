"""Read one project's journey from an instance's files, as data.

Given an instance root and a project, this module reads the project's journey folder and returns
what it holds: the picked seed's stations, the trail's entries and the open stations, each with
the path of the file it was read from. It only reads.

The rules it applies:

- A seed is a .md file directly in journey/nemawashi/ other than README.md, or a folder there that
  holds a seed.md. A seed is picked when exactly one is there. With none, or with more than one, no
  seed is picked, and the reading has no stations.
- A station is a line of the picked seed's text that begins, after any spaces or tabs, with "- [x]"
  for a ticked station or "- [ ]" for an unticked one. No other box form is a station. Its name is
  the text after the box, up to the first " — " or to the line's end, with the surrounding spaces
  removed.
- A trail entry is a .md file directly in journey/shukuba/trail/. Any other name there, and any
  folder, is not one.
- An open station is a .md file directly in journey/shukuba/ other than README.md. Its reached-when
  is the text under its "## Reached when" heading, up to the next line that begins "## " or to the
  file's end, with the blank lines at both ends removed. A station with no such heading has no
  reached-when.
- A project with no journey folder is an error, not an empty journey. Any other part that is
  missing gives an empty part, and that is not an error.

Stations come in the order their lines stand. Trail entries and open stations come in file-name
order.

The module reaches the disk only through the one collaborator handed to it, so a test can hand it a
fake. It uses Python's standard library alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from kensai_mcp.ports.journey import JourneyFiles

_CHECKLIST_LINE = re.compile(r"[ \t]*- \[( |x)\](.*)")
_NAME_CUT = " — "
_REACHED_WHEN_HEADING = "## Reached when"
_LEVEL_TWO_HEADING_PREFIX = "## "


@dataclass(frozen=True)
class ChecklistLine:
    name: str
    ticked: bool


def checklist_lines(text: str) -> tuple[ChecklistLine, ...]:
    """The checklist lines of a whole text, in the order they stand."""
    found: list[ChecklistLine] = []
    for line in text.split("\n"):
        match = _CHECKLIST_LINE.match(line)
        if match is None:
            continue
        after_box = match.group(2)
        if after_box.startswith(" "):
            after_box = after_box[1:]
        name = after_box.split(_NAME_CUT, 1)[0].strip()
        found.append(ChecklistLine(name=name, ticked=match.group(1) == "x"))
    return tuple(found)


def reached_when(text: str) -> str | None:
    """The text under the first `## Reached when` heading, or None when there is no heading."""
    lines = text.split("\n")
    heading_at = next(
        (index for index, line in enumerate(lines) if line.rstrip() == _REACHED_WHEN_HEADING),
        None,
    )
    if heading_at is None:
        return None
    section: list[str] = []
    for line in lines[heading_at + 1 :]:
        if line.startswith(_LEVEL_TWO_HEADING_PREFIX):
            break
        section.append(line)
    while section and not section[0].strip():
        section.pop(0)
    while section and not section[-1].strip():
        section.pop()
    return "\n".join(section)


@dataclass(frozen=True)
class Station:
    name: str
    ticked: bool
    path: Path


@dataclass(frozen=True)
class TrailEntry:
    name: str
    path: Path


@dataclass(frozen=True)
class OpenStation:
    name: str
    path: Path
    reached_when: str | None


@dataclass(frozen=True)
class JourneyReading:
    project: str
    instance_root: Path
    journey: Path
    seed_path: Path | None
    stations: tuple[Station, ...]
    trail: tuple[TrailEntry, ...]
    open_stations: tuple[OpenStation, ...]


class UnknownProjectError(LookupError):
    """The project has no journey folder under the instance root."""

    def __init__(self, project: str) -> None:
        super().__init__(project)
        self.project = project


class JourneyReader:
    """Reads one project's journey through the files it is handed; it constructs nothing."""

    def __init__(self, files: JourneyFiles) -> None:
        self._files = files

    def read(self, instance_root: Path, project: str) -> JourneyReading:
        journey = instance_root / "system" / "projects" / project / "journey"
        if not self._files.is_dir(journey):
            raise UnknownProjectError(project)
        seed_path = self._picked_seed(journey / "nemawashi")
        return JourneyReading(
            project=project,
            instance_root=instance_root,
            journey=journey,
            seed_path=seed_path,
            stations=self._stations(seed_path),
            trail=self._trail(journey / "shukuba" / "trail"),
            open_stations=self._open_stations(journey / "shukuba"),
        )

    def _markdown_files(self, directory: Path) -> list[Path]:
        """The `.md` files directly in a folder, ascending by file name."""
        return [
            directory / name
            for name in sorted(self._files.names(directory))
            if name.endswith(".md") and self._files.is_file(directory / name)
        ]

    def _picked_seed(self, seedbed: Path) -> Path | None:
        """The text file of the one seed in the seedbed, or None when none or several stand."""
        seed_files: list[Path] = []
        for name in sorted(self._files.names(seedbed)):
            entry = seedbed / name
            if name.endswith(".md") and name != "README.md" and self._files.is_file(entry):
                seed_files.append(entry)
            elif self._files.is_dir(entry) and self._files.is_file(entry / "seed.md"):
                seed_files.append(entry / "seed.md")
        return seed_files[0] if len(seed_files) == 1 else None

    def _stations(self, seed_path: Path | None) -> tuple[Station, ...]:
        if seed_path is None:
            return ()
        text = self._files.read_text(seed_path)
        return tuple(Station(line.name, line.ticked, seed_path) for line in checklist_lines(text))

    def _trail(self, trail_folder: Path) -> tuple[TrailEntry, ...]:
        return tuple(TrailEntry(path.name, path) for path in self._markdown_files(trail_folder))

    def _open_stations(self, shukuba: Path) -> tuple[OpenStation, ...]:
        return tuple(
            OpenStation(path.name, path, reached_when(self._files.read_text(path)))
            for path in self._markdown_files(shukuba)
            if path.name != "README.md"
        )

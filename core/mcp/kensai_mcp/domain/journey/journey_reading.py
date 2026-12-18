"""Read one project's journey from an instance's files, as data.

Given an instance root and a project, this module reads the project's journey folder and returns
what it holds: the picked seed's stations, the trail's entries and the open stations, each with
the path of the file it was read from. It only reads.

The rules it applies:

- A seed is a .md file directly in journey/nemawashi/ other than README.md, or a folder there that
  holds a seed.md. A seed is picked when exactly one is there. With none, or with more than one, no
  seed is picked, and the reading has no stations.
- A station is an item of the picked seed that the item grammar reads, through the SeedItems it is
  handed, with a tick that is open or ticked. Its name is the item's slug, else the item's name.
  Any other item is no station. This module states no rule of the grammar: not what an item is,
  not the section of the seed the items are read from, not how a name or a slug is read.
- A trail entry is a .md file directly in journey/shukuba/trail/. Any other name there, and any
  folder, is not one.
- An open station is a .md file directly in journey/shukuba/ other than README.md. Its reached-when
  is the text under its "## Reached when" heading, up to the next line that begins "## " or to the
  file's end, with the blank lines at both ends removed. A station with no such heading has no
  reached-when.
- A project with no journey folder is an error, not an empty journey. Any other part that is
  missing gives an empty part, and that is not an error.

Stations come in the order the items stand. Trail entries and open stations come in file-name
order.

The module reaches the disk only through the files collaborator handed to it, and the item grammar
only through the items collaborator handed to it, so a test can hand it a fake of each. It uses
Python's standard library alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kensai_mcp.domain.journey.seed_item_reading import ItemTick, SeedItems
from kensai_mcp.ports.journey import JourneyFiles

_REACHED_WHEN_HEADING = "## Reached when"
_LEVEL_TWO_HEADING_PREFIX = "## "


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
    """Reads one project's journey through the collaborators it is handed; it constructs nothing."""

    def __init__(self, files: JourneyFiles, items: SeedItems) -> None:
        self._files = files
        self._items = items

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
        readings = self._items.read(self._files.read_text(seed_path))
        return tuple(
            Station(
                name=reading.name if reading.slug is None else reading.slug,
                ticked=reading.tick is ItemTick.TICKED,
                path=seed_path,
            )
            for reading in readings
            if reading.tick in (ItemTick.OPEN, ItemTick.TICKED)
        )

    def _trail(self, trail_folder: Path) -> tuple[TrailEntry, ...]:
        return tuple(TrailEntry(path.name, path) for path in self._markdown_files(trail_folder))

    def _open_stations(self, shukuba: Path) -> tuple[OpenStation, ...]:
        return tuple(
            OpenStation(path.name, path, reached_when(self._files.read_text(path)))
            for path in self._markdown_files(shukuba)
            if path.name != "README.md"
        )

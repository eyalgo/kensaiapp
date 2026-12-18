"""The machine's answers to the ports of this package.

A folder is an instance root when it holds a file `AGENTS.md` and a folder `system/projects/`. A
main checkout, each change worktree of one and a satellite each hold both, and no folder inside one
of them does. The journey's files and the change walk's state file are read from the disk as UTF-8.
A skill's launcher.md is read from the disk, found through `skill_path.py`, and a served skill's
files are read from its folder as bytes, any `__pycache__` folder left out. A program is run as a
subprocess, with its two streams kept in temporary files so that the call waits for nothing the
program leaves running. The item grammar's reading of a seed's text is had by running a program
that holds the grammar, with the text on its standard input, and reading the JSON it writes.
`server.py` builds the adapters here and hands each to the module that
needs it.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO

import skill_path
from kensai_mcp.domain.journey.launcher_call import LauncherEnding, LauncherProcess
from kensai_mcp.domain.journey.seed_item_reading import (
    ItemTick,
    SeedItemReading,
    SeedItems,
    SeedItemsUnreadable,
)
from kensai_mcp.ports.journey import (
    ChangeStateFiles,
    InstanceRootMarks,
    JourneyFiles,
    LauncherDeclarations,
    SkillFiles,
)

_AGENTS_FILE = "AGENTS.md"
_PROJECTS_FOLDER = Path("system") / "projects"
_LAUNCHER_FILE = "launcher.md"
_READING_KEYS = {"tick", "name", "slug"}


class DiskInstanceRootMarks(InstanceRootMarks):
    """Reads the marks of an instance root from the disk."""

    def is_instance_root(self, folder: Path) -> bool:
        return (folder / _AGENTS_FILE).is_file() and (folder / _PROJECTS_FOLDER).is_dir()


class DiskJourneyFiles(JourneyFiles):
    """Reads a journey's files from the disk."""

    def is_dir(self, path: Path) -> bool:
        return path.is_dir()

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def names(self, directory: Path) -> list[str]:
        """The names of the entries directly in a folder, unsorted; `[]` when it is no folder."""
        if not directory.is_dir():
            return []
        return [entry.name for entry in directory.iterdir()]

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")


class DiskChangeStateFiles(ChangeStateFiles):
    """Reads a change walk's state file from the disk."""

    def read_text(self, path: Path) -> str:
        """The file's text, decoded as UTF-8. A missing file raises FileNotFoundError."""
        return path.read_text(encoding="utf-8")


class DiskLauncherDeclarations(LauncherDeclarations):
    """Reads a skill's launcher.md from the disk."""

    def __init__(self, skills_root: Path) -> None:
        self._skills_root = skills_root

    def read(self, skill: str) -> str | None:
        """The text of the skill's launcher.md, or None when no one skill folder holds one."""
        resolution = skill_path.resolve_skill_dir(self._skills_root, skill)
        if resolution.status != skill_path.FOUND:
            return None
        try:
            return (resolution.path / _LAUNCHER_FILE).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None


class SubprocessLauncherProcess(LauncherProcess):
    """Runs one program as a subprocess and reports how it ended."""

    def run(self, argv: tuple[str, ...], cwd: Path) -> LauncherEnding:
        """Start `argv[0]` in `cwd` and return when that program exits, whatever it left running."""
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            try:
                process = subprocess.Popen(
                    argv,
                    cwd=cwd,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                )
            except OSError as error:
                return LauncherEnding(
                    exit_status=None, signal=None, stdout="", stderr="", launch_error=str(error)
                )
            returncode = process.wait()
            return LauncherEnding(
                exit_status=None if returncode < 0 else returncode,
                signal=-returncode if returncode < 0 else None,
                stdout=_taken(stdout),
                stderr=_taken(stderr),
                launch_error=None,
            )


def _taken(stream: BinaryIO) -> str:
    """What the stream holds now, from its start to its current end, decoded as UTF-8."""
    stream.seek(0)
    return stream.read().decode("utf-8", errors="replace")


class DiskSkillFiles(SkillFiles):
    """Reads a skill's folder from the disk. A file of the skill is a regular file reached from the
    folder through no link, with no second hard link, and outside any `__pycache__` folder. A
    folder that is itself a link holds none. The same test is made again on every read, and the
    read opens the file without following a link and without blocking, then reads it only when
    what it opened is a regular file with one link, so a file swapped for a link or a pipe after it
    was listed is not read and cannot hang the server.

    The guard is against accident, not against a writer: whoever can write into the instance while
    the server runs can already change the server and the skills themselves, so a folder above a
    skill's, swapped while the server runs, is not guarded."""

    def files_under(self, folder: Path) -> list[Path]:
        if folder.is_symlink() or not folder.is_dir():
            return []
        return [
            relative
            for path in folder.rglob("*")
            for relative in [path.relative_to(folder)]
            if _is_file_of(folder, relative)
        ]

    def read_bytes(self, folder: Path, relative: Path) -> bytes:
        if not _is_file_of(folder, relative):
            raise FileNotFoundError(f"{relative} is no file of the skill's folder")
        return _read_regular(folder / relative)


def _read_regular(path: Path) -> bytes:
    """The bytes of a regular file with one link, opened without following a link or blocking."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
            raise FileNotFoundError(f"{path.name} is no regular file with one link")
        chunks = []
        while chunk := os.read(descriptor, 1 << 20):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _is_file_of(folder: Path, relative: Path) -> bool:
    if relative.is_absolute() or ".." in relative.parts or "__pycache__" in relative.parts:
        return False
    if folder.is_symlink():
        return False
    for depth in range(1, len(relative.parts) + 1):
        if (folder / Path(*relative.parts[:depth])).is_symlink():
            return False
    path = folder / relative
    try:
        status = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(status.st_mode) and status.st_nlink == 1


class ProgramSeedItems(SeedItems):
    """Reads a seed's items by running the program that holds the item grammar."""

    def __init__(self, command: tuple[str, ...]) -> None:
        self._command = command

    def read(self, text: str) -> tuple[SeedItemReading, ...]:
        """Run the command once with `text` on its standard input, and read the JSON it wrote.

        Raises `SeedItemsUnreadable` when the program cannot be started, ends other than with exit
        status 0, or writes anything but an array of the three-key objects the program documents.
        """
        try:
            ended = subprocess.run(
                self._command, input=text.encode("utf-8"), capture_output=True, check=False
            )
        except OSError as error:
            raise SeedItemsUnreadable(
                f"the seed-items program could not be started: {error}"
            ) from error
        if ended.returncode != 0:
            raise SeedItemsUnreadable(_how_it_ended(ended))
        try:
            written = json.loads(ended.stdout.decode("utf-8"))
        except ValueError as error:
            raise SeedItemsUnreadable(
                f"the seed-items program wrote output that is not JSON: {error}"
            ) from error
        if not isinstance(written, list):
            raise SeedItemsUnreadable("the seed-items program did not write an array")
        return tuple(_reading_of(entry) for entry in written)


def _how_it_ended(ended: subprocess.CompletedProcess[bytes]) -> str:
    """The message for a program that ended other than with exit status 0."""
    how = (
        f"was ended by signal {-ended.returncode}"
        if ended.returncode < 0
        else f"exited with status {ended.returncode}"
    )
    return (
        f"the seed-items program {how}; "
        f"standard error: {ended.stderr.decode('utf-8', errors='replace').strip()}"
    )


def _reading_of(entry: object) -> SeedItemReading:
    """One written object as a reading; anything but the program's own shape is unreadable."""
    wrong_shape = SeedItemsUnreadable(
        f"the seed-items program wrote an item of the wrong shape: {entry!r}"
    )
    if not isinstance(entry, dict) or set(entry) != _READING_KEYS:
        raise wrong_shape
    tick, name, slug = entry["tick"], entry["name"], entry["slug"]
    if not isinstance(name, str) or not (slug is None or isinstance(slug, str)):
        raise wrong_shape
    try:
        return SeedItemReading(tick=None if tick is None else ItemTick(tick), name=name, slug=slug)
    except ValueError as error:
        raise SeedItemsUnreadable(
            f"the seed-items program wrote a tick it does not document: {tick!r}"
        ) from error

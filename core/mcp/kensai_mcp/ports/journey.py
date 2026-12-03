"""The ports of this package: what a module is handed in order to reach the machine.

Each class names its methods and holds no logic. `adapters.py` answers each one from the machine,
and the module that needs one is handed an instance of it: `instance_root.py` the marks of an
instance root, `journey_reading.py` the journey's files, `change_step_reading.py` and
`walk_states_reading.py` a walk's state file, `refine_reports_reading.py` the journey's files and
the process that runs git, `journey_moves.py` the skills' launcher declarations and the process
that runs the skill launcher, `owner_launchers.py` the process that runs the owner's launchers,
and `skill_serving.py` the files of the skills it serves. The process port is the same in all three, and each is handed an instance of its own. This module
imports nothing that reaches the machine.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kensai_mcp.domain.journey.launcher_call import LauncherEnding


class InstanceRootMarks:
    """The port of the instance-root marker."""

    def is_instance_root(self, folder: Path) -> bool:
        """Whether the folder is an instance root."""
        raise NotImplementedError


class JourneyFiles:
    """The one port through which the reading of a journey touches the disk."""

    def is_dir(self, path: Path) -> bool:
        raise NotImplementedError

    def is_file(self, path: Path) -> bool:
        raise NotImplementedError

    def names(self, directory: Path) -> list[str]:
        """The names of the entries directly in a folder, unsorted; `[]` when it is no folder."""
        raise NotImplementedError

    def read_text(self, path: Path) -> str:
        raise NotImplementedError


class ChangeStateFiles:
    """The port through which the reading of a walk's state file, of any kind, touches the disk."""

    def read_text(self, path: Path) -> str:
        """The file's text, decoded as UTF-8. A missing file raises FileNotFoundError."""
        raise NotImplementedError


class LauncherDeclarations:
    """The port that reads a skill's launcher.md."""

    def read(self, skill: str) -> str | None:
        """The text of the skill's launcher.md, or None when no one skill folder holds one."""
        raise NotImplementedError


class LauncherProcess:
    """The port that runs one program and reports how it ended."""

    def run(self, argv: tuple[str, ...], cwd: Path) -> LauncherEnding:
        """Start `argv[0]` in `cwd` and return when that program exits, whatever it left running."""
        raise NotImplementedError


class SkillFiles:
    """The port through which skill serving reads a skill's folder."""

    def files_under(self, folder: Path) -> list[Path]:
        """Every file under the folder, at any depth, as paths relative to it; `[]` when none."""
        raise NotImplementedError

    def read_bytes(self, folder: Path, relative: Path) -> bytes:
        """The bytes of the file at `relative` inside `folder`. Raises an OSError when that is no
        file of the folder as `files_under` names them, whatever changed since it was listed."""
        raise NotImplementedError

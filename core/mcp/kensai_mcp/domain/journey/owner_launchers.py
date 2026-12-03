"""The owner's five launchers, as the journey server runs them: the closed list and one call's run.

The five are the launchers the owner runs by hand for a project, each named by its folder under
core/launchers/: walk, change, build-idea, product-docs and prd-and-finish-line, in that order. No
other name is one of them, so the skill launcher, product-card, product-skeleton and the kaizen
launchers are never run from here.

Each of the five is run in one of three ways. Each way passes the launcher the project, then the
way's own flag where it has one, and nothing else:

- a start runs <folder>/<name>/launcher.sh <project>;
- a stop runs <folder>/<name>/launcher.sh <project> --stop;
- a preview runs <folder>/<name>/launcher.sh <project> --dry-run.

<folder> is the launchers folder the module is handed: launchers/ in the core/ folder that holds
the server, unless the server was started with --launchers-folder. It is used as given, never
resolved. The program runs with the instance root as its working directory, because each launcher
reads the instance root from there, and no option names the root.

A call is judged before anything runs, in this order, and the first check that fails is the answer:

- the instance root holds a NUL character;
- project is missing, is not a string, is empty, is "." or "..", holds a slash or a backslash,
  holds a NUL character, or begins with "-";
- launcher is missing, is not a string, or is not one of the five.

A refused call runs nothing, and it names the input it failed on and why. A call that passes runs
one program once, through the process port of ports.py, and returns that program's ending, from
launcher_call.py, unchanged. This module holds no message and no protocol text, because the server
words each refusal. It imports no adapter.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.ports.journey import LauncherProcess

LAUNCHERS: tuple[str, ...] = ("walk", "change", "build-idea", "product-docs", "prd-and-finish-line")

_PROGRAM = "launcher.sh"
_NUL = "\0"
_SEPARATORS = ("/", "\\")
_FLAG_START = "-"
_DOT_NAMES = (".", "..")
_INSTANCE_ROOT = "instance_root"
_PROJECT = "project"
_LAUNCHER = "launcher"


class LauncherOperation(Enum):
    """The three ways a launcher is run."""

    START = "start"
    STOP = "stop"
    PREVIEW = "preview"


# What each operation passes after the project.
_ARGUMENTS: dict[LauncherOperation, tuple[str, ...]] = {
    LauncherOperation.START: (),
    LauncherOperation.STOP: ("--stop",),
    LauncherOperation.PREVIEW: ("--dry-run",),
}


class LauncherRefusalReason(str, Enum):
    """Why a call is refused before a launcher runs."""

    MISSING = "missing"
    NOT_A_STRING = "not-a-string"
    EMPTY = "empty"
    IS_DOT = "is-dot"
    HOLDS_A_SEPARATOR = "holds-a-separator"
    HOLDS_A_NUL = "holds-a-nul"
    LOOKS_LIKE_A_FLAG = "looks-like-a-flag"
    NOT_A_LAUNCHER = "not-a-launcher"


@dataclass(frozen=True)
class LauncherRefused:
    """A call refused before anything ran, with the input that earned it: `instance_root`,
    `project` or `launcher`."""

    reason: LauncherRefusalReason
    input: str


class LauncherRunner:
    """Judges one call and, when it passes, runs the one launcher program through the process
    port it is handed, found under the launchers folder it is handed."""

    def __init__(self, process: LauncherProcess, launchers_folder: Path) -> None:
        self._process = process
        self._launchers_folder = launchers_folder

    def run(
        self, operation: LauncherOperation, instance_root: Path, values: Mapping[str, object]
    ) -> LauncherRefused | LauncherEnding:
        """Refuse the call, or run the launcher once for it and return how it ended."""
        refusal = _refusal(instance_root, values)
        if refusal is not None:
            return refusal
        program = self._launchers_folder / values[_LAUNCHER] / _PROGRAM
        argv = (str(program), values[_PROJECT], *_ARGUMENTS[operation])
        return self._process.run(argv, instance_root)


def _refusal(instance_root: Path, values: Mapping[str, object]) -> LauncherRefused | None:
    """The first refusal a call earns, in the order the checks are listed, or None."""
    if _NUL in str(instance_root):
        return LauncherRefused(LauncherRefusalReason.HOLDS_A_NUL, _INSTANCE_ROOT)
    project_reason = _project_reason(values)
    if project_reason is not None:
        return LauncherRefused(project_reason, _PROJECT)
    launcher_reason = _launcher_reason(values)
    if launcher_reason is not None:
        return LauncherRefused(launcher_reason, _LAUNCHER)
    return None


def _project_reason(values: Mapping[str, object]) -> LauncherRefusalReason | None:
    """Stricter than a move's value: any name beginning with a dash may be read as a flag."""
    if _PROJECT not in values:
        return LauncherRefusalReason.MISSING
    project = values[_PROJECT]
    if not isinstance(project, str):
        return LauncherRefusalReason.NOT_A_STRING
    if project == "":
        return LauncherRefusalReason.EMPTY
    if project in _DOT_NAMES:
        return LauncherRefusalReason.IS_DOT
    if any(separator in project for separator in _SEPARATORS):
        return LauncherRefusalReason.HOLDS_A_SEPARATOR
    if _NUL in project:
        return LauncherRefusalReason.HOLDS_A_NUL
    if project.startswith(_FLAG_START):
        return LauncherRefusalReason.LOOKS_LIKE_A_FLAG
    return None


def _launcher_reason(values: Mapping[str, object]) -> LauncherRefusalReason | None:
    if _LAUNCHER not in values:
        return LauncherRefusalReason.MISSING
    launcher = values[_LAUNCHER]
    if not isinstance(launcher, str):
        return LauncherRefusalReason.NOT_A_STRING
    if launcher not in LAUNCHERS:
        return LauncherRefusalReason.NOT_A_LAUNCHER
    return None

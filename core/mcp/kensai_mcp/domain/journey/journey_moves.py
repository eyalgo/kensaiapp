"""The journey moves the server can ask for, what each skill declares, and the judging of a call.

A move is a skill on the list this module holds, with the seat that owns it: pm, principal-pm or
scrum-master. The skill launcher starts the skill as a run of its own. The list is closed, and it
is the owner's to change: a skill becomes a move, or stops being one, only by an edit to the list.
The server can offer these moves and no others.

For each move the module reads its skill's launcher.md through the collaborator handed to it, which
finds the file by the skill's name. It reads two fields the way launchers/skill/launcher.sh reads
a field: the first line that begins with the field's label, less the label, anything from "<!--"
on, and the spaces around what is left. The Agent field must name the move's seat. The Arguments
field declares the move's arguments in order, <name> for a required one and [<name>] for an
optional one, every required one before any optional one, and no name twice. A move whose file is
missing or cannot be read, names another agent, or has an Arguments field that does not read that
way is left out with its reason, and the other moves are kept.

A call is judged before anything runs. It is refused, naming the input, when a required argument is
missing, when an argument is given after an optional one left out, when a value is not a string or
holds a NUL, or when the launcher would read a value as one of its own options: one that begins with
"--", or one that begins with "-" and holds no whitespace. A call that passes runs the launcher
once, as <launcher> --instance-root <root> <skill> followed by the values in the order the Arguments
field declares them, with the root as its working directory. It never passes the launcher
--dry-run, a provider, a model tier or an agent. The agent the run goes under is the one the
skill's launcher.md names.

The module reaches the disk only through one port handed to it, and runs the launcher only through
another, both from ports.py, so a test can hand it a fake for each.

It uses Python's standard library alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.ports.journey import LauncherDeclarations, LauncherProcess

_COMMENT_START = "<!--"
_ARGUMENT_NAME = r"[a-z0-9][a-z0-9-]*"
_REQUIRED_ARGUMENT = re.compile(rf"^<({_ARGUMENT_NAME})>$")
_OPTIONAL_ARGUMENT = re.compile(rf"^\[<({_ARGUMENT_NAME})>\]$")
_NUL = "\0"
# The six characters of the launcher's `[[:space:]]`, never `str.isspace`, which counts more.
_LAUNCHER_WHITESPACE = " \t\n\v\f\r"
_INSTANCE_ROOT = "instance_root"


@dataclass(frozen=True)
class Move:
    """One journey move: the skill that makes it and the seat that owns it."""

    skill: str
    seat: str


@dataclass(frozen=True)
class Argument:
    """One argument a skill's launcher.md declares, required or optional."""

    name: str
    required: bool


@dataclass(frozen=True)
class MoveDeclaration:
    """A move whose launcher.md names its seat's agent and whose arguments read."""

    skill: str
    seat: str
    arguments: tuple[Argument, ...]


# The moves, in the order the server lists their tools.
MOVES: tuple[Move, ...] = (
    Move("seed-pick", "pm"),
    Move("stations-from-seed", "pm"),
    Move("stations-blind-review", "pm"),
    Move("shukuba-open", "pm"),
    Move("tobiishi-open", "pm"),
    Move("shukuba-refine", "pm"),
    Move("tobiishi-drop", "pm"),
    Move("shukuba-retire", "scrum-master"),
    Move("nemawashi-retire", "scrum-master"),
    Move("nemawashi-refine", "principal-pm"),
    Move("seeds-from-product-docs", "principal-pm"),
    Move("product-fdr", "principal-pm"),
)


class LeftOutReason(str, Enum):
    """Why a move is not offered."""

    NO_LAUNCHER_MD = "no-launcher-md"
    UNREADABLE_LAUNCHER_MD = "unreadable-launcher-md"
    ANOTHER_AGENT = "another-agent"
    UNREADABLE_ARGUMENTS = "unreadable-arguments"


@dataclass(frozen=True)
class LeftOutMove:
    """A move not offered, with the reason and the detail that names it: the agent found, the
    token that did not read, or the error the read raised."""

    skill: str
    reason: LeftOutReason
    detail: str


@dataclass(frozen=True)
class DeclaredMoves:
    """What reading every move's launcher.md made: the moves to offer, and those left out."""

    moves: tuple[MoveDeclaration, ...]
    left_out: tuple[LeftOutMove, ...]


class _UnreadableArguments(Exception):
    """An Arguments field holds a token that does not read, named in the message."""


def declared_moves(declarations: LauncherDeclarations, moves: tuple[Move, ...]) -> DeclaredMoves:
    """Read each move's launcher.md, in the order given, and split the moves into those declared
    and those left out. One bad file leaves one move out and keeps the others."""
    declared: list[MoveDeclaration] = []
    left_out: list[LeftOutMove] = []
    for move in moves:
        try:
            text = declarations.read(move.skill)
        except (OSError, UnicodeDecodeError) as error:
            reason = LeftOutReason.UNREADABLE_LAUNCHER_MD
            left_out.append(LeftOutMove(move.skill, reason, str(error)))
            continue
        if text is None:
            left_out.append(LeftOutMove(move.skill, LeftOutReason.NO_LAUNCHER_MD, ""))
            continue
        agent = _field(text, "Agent") or ""
        if agent != move.seat:
            left_out.append(LeftOutMove(move.skill, LeftOutReason.ANOTHER_AGENT, agent))
            continue
        try:
            arguments = _arguments(_field(text, "Arguments") or "")
        except _UnreadableArguments as error:
            left_out.append(LeftOutMove(move.skill, LeftOutReason.UNREADABLE_ARGUMENTS, str(error)))
            continue
        declared.append(MoveDeclaration(move.skill, move.seat, arguments))
    return DeclaredMoves(moves=tuple(declared), left_out=tuple(left_out))


def _field(text: str, label: str) -> str | None:
    """A launcher.md field read as `launcher.sh`'s `field()` reads it: the first line that begins
    `**<label>:**`, less the label, anything from `<!--` on, and the spaces around what is left."""
    prefix = f"**{label}:**"
    for line in text.split("\n"):
        if line.startswith(prefix):
            return line[len(prefix) :].split(_COMMENT_START, 1)[0].strip()
    return None


def _arguments(field: str) -> tuple[Argument, ...]:
    """The arguments an Arguments field declares, in its order."""
    arguments: list[Argument] = []
    for token in field.split():
        required = _REQUIRED_ARGUMENT.match(token)
        optional = _OPTIONAL_ARGUMENT.match(token)
        if required is None and optional is None:
            raise _UnreadableArguments(token)
        name = (required or optional).group(1)
        if required is not None and any(not argument.required for argument in arguments):
            raise _UnreadableArguments(token)
        if any(argument.name == name for argument in arguments):
            raise _UnreadableArguments(token)
        arguments.append(Argument(name=name, required=required is not None))
    return tuple(arguments)


class RefusalReason(str, Enum):
    """Why a call is refused before the launcher runs."""

    MISSING = "missing"
    NOT_A_STRING = "not-a-string"
    HOLDS_A_NUL = "holds-a-nul"
    LOOKS_LIKE_A_FLAG = "looks-like-a-flag"
    AFTER_A_MISSING_ARGUMENT = "after-a-missing-argument"


@dataclass(frozen=True)
class MoveRefused:
    """A call refused before anything ran, with the name of the input that earned it."""

    reason: RefusalReason
    argument: str


class MoveAsker:
    """Judges one call and, when it passes, makes the one launcher call."""

    def __init__(self, process: LauncherProcess, launcher: Path) -> None:
        self._process = process
        self._launcher = launcher

    def ask(
        self, move: MoveDeclaration, instance_root: Path, values: dict[str, object]
    ) -> MoveRefused | LauncherEnding:
        """Refuse the call, or run the launcher once for it and return how it ended."""
        if _NUL in str(instance_root):
            return MoveRefused(RefusalReason.HOLDS_A_NUL, _INSTANCE_ROOT)
        refusal = _refusal(move, values)
        if refusal is not None:
            return refusal
        given = [values[argument.name] for argument in move.arguments if argument.name in values]
        argv = (str(self._launcher), "--instance-root", str(instance_root), move.skill, *given)
        return self._process.run(argv, instance_root)


def _refusal(move: MoveDeclaration, values: dict[str, object]) -> MoveRefused | None:
    """The first refusal a call's values earn, in declaration order, or None."""
    left_out = False
    for argument in move.arguments:
        if argument.name not in values:
            if argument.required:
                return MoveRefused(RefusalReason.MISSING, argument.name)
            left_out = True
            continue
        if left_out:
            return MoveRefused(RefusalReason.AFTER_A_MISSING_ARGUMENT, argument.name)
        value = values[argument.name]
        if not isinstance(value, str):
            return MoveRefused(RefusalReason.NOT_A_STRING, argument.name)
        if _NUL in value:
            return MoveRefused(RefusalReason.HOLDS_A_NUL, argument.name)
        if _read_as_a_flag(value):
            return MoveRefused(RefusalReason.LOOKS_LIKE_A_FLAG, argument.name)
    return None


def _read_as_a_flag(value: str) -> bool:
    """The launcher's own `case`: `--*` is a flag, and `-*[[:space:]]*` is a value."""
    if value.startswith("--"):
        return True
    return value.startswith("-") and not any(mark in value for mark in _LAUNCHER_WHITESPACE)

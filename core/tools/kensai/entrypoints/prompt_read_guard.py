#!/usr/bin/env python3
"""PreToolUse `Read|Grep|Bash` hook — deny a developer run a direct read of its phase prompts.

WHY THIS EXISTS: a developer run is meant to ask `phase_prompt.py` for each phase's prompt, which
hands it over only in that phase. A run that opens a `prompts/` file itself reads a phase it has not
reached, and nothing in the program can see it. This hook is the half of the rule that Claude can
enforce before the read happens; on another provider the commit refusal of `check_phase_commit.py`
is the enforcement.

It acts only where the run is a developer seat that carries a phase ledger, because other seats'
skills read the developer's prompts for their own rules and a hand-run session has no ledger. A
`Read` or `Grep` path is resolved with `realpath`, so the plugin's symlinked copy and the pin's real
folder are one folder. A `Bash` command is judged on its text alone: it is denied when it names
`development-implementation/prompts` and no `/.worktrees/` path, so a read of another copy of the
skill under a change worktree passes.

Fails open on every error: a hook that raises must not break a session.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

__version__ = "1.0.0"

SEAT_VARIABLE = "KENSAIAPP_SEAT"
LEDGER_VARIABLE = "KENSAIAPP_PHASE_LEDGER"
DEVELOPER_SEAT = "developer"
_SKILL_FOLDER = Path("skills/developer/.claude/skills/development-implementation")
_BASH_NAMES = "development-implementation/prompts"
_ANOTHER_COPY = "/.worktrees/"
_REASON = (
    "prompt_read_guard: the development-implementation prompts are handed out by "
    "phase_prompt.py — ask it for the phase"
)


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _path_denied(raw: object, *, tool: str, skill: Path) -> bool:
    """Whether a `Read` or `Grep` path reaches the guarded folder. A `Grep` also reaches it through
    the skill folder that holds it."""
    if not isinstance(raw, str) or not raw:
        return False
    path = Path(os.path.realpath(raw))
    prompts = skill / "prompts"
    if _inside(path, prompts):
        return True
    return tool == "Grep" and path == skill


def _denied(payload: dict, skill: Path) -> bool:
    tool = payload.get("tool_name")
    arguments = payload.get("tool_input")
    if not isinstance(arguments, dict):
        return False
    if tool == "Read":
        return _path_denied(arguments.get("file_path"), tool=tool, skill=skill)
    if tool == "Grep":
        return _path_denied(arguments.get("path"), tool=tool, skill=skill)
    if tool == "Bash":
        command = arguments.get("command")
        return isinstance(command, str) and _BASH_NAMES in command and _ANOTHER_COPY not in command
    return False


def run(stdin: bytes, environ: Mapping[str, str], *, core_root: Path, stdout: TextIO) -> None:
    """The hook's whole behaviour, with every collaborator given. `core_root` is the `core/` folder
    this hook file sits in; the guarded skill is the one beside it. Raises whatever fails."""
    if environ.get(SEAT_VARIABLE) != DEVELOPER_SEAT or not environ.get(LEDGER_VARIABLE):
        return
    try:
        payload = json.loads(stdin)
    except ValueError:
        return  # a payload that does not parse is silence
    if not isinstance(payload, dict):
        return
    skill = Path(os.path.realpath(core_root.parent / _SKILL_FOLDER))
    if not _denied(payload, skill):
        return
    stdout.write(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": _REASON,
        }
    }))


def main() -> int:
    """The composition root: the one place the real stdin, environment and stdout are read. Any
    failure is silence and exit 0."""
    try:
        core_root = Path(__file__).resolve().parents[3]
        run(sys.stdin.buffer.read(), os.environ, core_root=core_root, stdout=sys.stdout)
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

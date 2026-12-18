"""Which project a walk's end hook hands back to build-idea.

A walk may end by running a hook, and a chain walk that build-idea started names the build-idea
launcher there, followed by the project it resumes. The hook's first word ends with
`BUILD_IDEA_LAUNCHER_PATH` and its second word is the project. The hook is read the way the engine
reads it, with `shlex.split`, so a hook written word by word in quotes reads the same as a bare one.
This module is pure, and reads only the hook it is handed.
"""

from __future__ import annotations

import shlex

__version__ = "1.0.0"

__all__ = ["BUILD_IDEA_LAUNCHER_PATH", "resumed_project"]

BUILD_IDEA_LAUNCHER_PATH = "core/launchers/build-idea/launcher.sh"


def resumed_project(on_end: str) -> str:
    """The project the end hook `on_end` resumes build-idea for, or "" where it resumes none."""
    try:
        words = shlex.split(on_end)
    except ValueError:
        return ""
    for at, word in enumerate(words[:-1]):
        if word.endswith(BUILD_IDEA_LAUNCHER_PATH):
            return words[at + 1]
    return ""

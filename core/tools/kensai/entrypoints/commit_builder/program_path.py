"""Where a core holds the commit builder's runner and program: the one place that says it."""

from __future__ import annotations

_RUNNER = "tools/locked_python.sh"
_PROGRAM = "tools/kensai/entrypoints/commit_builder/commit_builder.py"


def builder_command(core_dir: str) -> tuple[str, str]:
    """The runner, then the program file, each by its path under `core_dir`."""
    return f"{core_dir}/{_RUNNER}", f"{core_dir}/{_PROGRAM}"


def builder_program(core_dir: str) -> str:
    """The program file's path under `core_dir`: the second word of `builder_command`."""
    return builder_command(core_dir)[1]

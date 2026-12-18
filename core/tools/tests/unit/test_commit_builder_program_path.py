"""Layer-1 tests of where a core holds the commit builder's runner and program (CP-2831, CP-2836).

`program_path` is the one place that says it, so each caller names the program file through it.
"""

from __future__ import annotations

from kensai.entrypoints.commit_builder import program_path

_RUNNER = "/c/tools/locked_python.sh"
_PROGRAM = "/c/tools/kensai/entrypoints/commit_builder/commit_builder.py"


def test_builder_command_names_the_runner_then_the_program_under_a_core():
    assert program_path.builder_command("/c") == (_RUNNER, _PROGRAM)


def test_builder_program_names_the_program_file_under_a_core():
    assert program_path.builder_program("/c") == _PROGRAM


def test_builder_program_is_the_second_word_of_builder_command():
    core = "/some/other/core"

    assert program_path.builder_program(core) == program_path.builder_command(core)[1]

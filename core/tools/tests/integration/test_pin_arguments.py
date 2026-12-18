"""Contract tests for the shared launcher argument reader."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
import pytest


_PIN_ARGUMENTS = Path(__file__).resolve().parents[2] / "kensai/domain/pin_arguments.sh"


# --- `pin_instance_root` and `pin_argument_refusal`: one reading of the leading flag ---

_ENTRY_IDENTITY = "probe-launcher"

_INSTANCE_ROOT_WRAPPER = """#!/usr/bin/env bash
set -euo pipefail
source "{lib}"
status=0
pin_instance_root {identity} "$@" || status=$?
echo "status=${{status}}"
echo "cwd=$(pwd -P)"
echo "root=${{INSTANCE_ROOT:-}}"
echo "taken=${{PIN_INSTANCE_ROOT_TAKEN:-}}"
"""

_ARGUMENT_REFUSAL_WRAPPER = """#!/usr/bin/env bash
set -euo pipefail
source "{lib}"
pin_argument_refusal "$@"
"""


def _source_and_call(
    tmp_path: Path, wrapper_text: str, *args: str, env: dict | None = None
) -> subprocess.CompletedProcess:
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text(wrapper_text.format(lib=_PIN_ARGUMENTS, identity=_ENTRY_IDENTITY))
    return subprocess.run(
        ["bash", str(wrapper), *args],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), **(env or {})},
    )


def _instance_root(tmp_path: Path, *args: str, env: dict | None = None):
    result = _source_and_call(tmp_path, _INSTANCE_ROOT_WRAPPER, *args, env=env)
    assert result.returncode == 0, result.stderr
    return result, dict(line.split("=", 1) for line in result.stdout.splitlines())


def _assert_entered(tmp_path: Path, expected: Path, taken: str, *args: str, env=None):
    result, seen = _instance_root(tmp_path, *args, env=env)
    assert seen["status"] == "0", result.stderr
    assert seen["cwd"] == str(expected.resolve())
    assert Path(seen["root"]).is_absolute()
    assert Path(seen["root"]).resolve() == expected.resolve()
    assert seen["taken"] == taken
    assert result.stderr == ""


def _assert_refused(tmp_path: Path, *args: str) -> str:
    """The call returns 1, enters nothing and says why on exactly one line, which is returned."""
    result, seen = _instance_root(tmp_path, *args)
    assert seen["status"] == "1"
    assert seen["cwd"] == str(tmp_path.resolve())
    (line,) = result.stderr.splitlines()
    assert line.startswith(f"{_ENTRY_IDENTITY}: ")
    assert "--instance-root" in line
    return line


def test_instance_root_without_a_pair_is_the_working_directory(tmp_path):
    _assert_entered(tmp_path, tmp_path, "0", "project", "--dry-run")


def test_instance_root_with_no_arguments_at_all_succeeds(tmp_path):
    _assert_entered(tmp_path, tmp_path, "0")


def test_instance_root_takes_an_absolute_pair(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    _assert_entered(tmp_path, target, "2", "--instance-root", str(target), "project")


def test_instance_root_resolves_a_relative_dir_from_the_working_directory(tmp_path):
    (tmp_path / "sub").mkdir()
    _assert_entered(tmp_path, tmp_path / "sub", "2", "--instance-root", "sub")


def test_instance_root_relative_dir_ignores_cdpath(tmp_path):
    (tmp_path / "sub").mkdir()
    decoy = tmp_path / "decoy"
    (decoy / "sub").mkdir(parents=True)
    _assert_entered(
        tmp_path, tmp_path / "sub", "2", "--instance-root", "sub", env={"CDPATH": str(decoy)}
    )


def test_instance_root_enters_a_directory_named_dash(tmp_path):
    (tmp_path / "-").mkdir()
    _assert_entered(tmp_path, tmp_path / "-", "2", "--instance-root", "-")


@pytest.mark.parametrize("absolute", [False, True], ids=["relative", "absolute"])
def test_instance_root_enters_a_directory_whose_name_contains_spaces(tmp_path, absolute):
    target = tmp_path / "instance with spaces"
    target.mkdir()
    argument = str(target) if absolute else target.name

    _assert_entered(tmp_path, target, "2", "--instance-root", argument, "project")


def test_instance_root_refuses_a_second_flag_before_entering_the_first_directory(tmp_path):
    target = tmp_path / "another-instance"
    target.mkdir()

    line = _assert_refused(
        tmp_path, "--instance-root", str(target), "project", "--instance-root", "."
    )

    assert "unknown argument: --instance-root" in line


def test_instance_root_refuses_an_empty_dir(tmp_path):
    line = _assert_refused(tmp_path, "--instance-root", "", "project")
    assert line == (
        f"{_ENTRY_IDENTITY}: the directory after --instance-root is empty — name a directory, "
        "or leave --instance-root out to use the working directory"
    )


def test_instance_root_refuses_a_missing_dir_argument(tmp_path):
    line = _assert_refused(tmp_path, "--instance-root")
    assert line == (
        f"{_ENTRY_IDENTITY}: '--instance-root' needs a directory after it, and nothing follows it"
    )


@pytest.mark.parametrize("name", ["missing", "a-file"])
def test_instance_root_refuses_a_path_that_is_not_a_directory(tmp_path, name):
    (tmp_path / "a-file").write_text("")
    line = _assert_refused(tmp_path, "--instance-root", name, "project")
    assert line == (
        f"{_ENTRY_IDENTITY}: --instance-root '{name}' is not a directory this launch can enter"
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root can enter a mode-000 directory")
def test_instance_root_refuses_a_directory_it_cannot_enter(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o000)
    try:
        line = _assert_refused(tmp_path, "--instance-root", "locked")
    finally:
        locked.chmod(0o755)
    assert "'locked' is not a directory this launch can enter" in line


@pytest.mark.parametrize(
    "args",
    [
        ("project", "--instance-root", "."),
        ("project", "--instance-root", ".", "document"),
        ("--dry-run", "--instance-root", "."),
        ("--instance-root", ".", "project", "--instance-root", "."),
        ("--instance-root", ".", "--instance-root", "."),
    ],
    ids=["after-positional", "between-positionals", "after-flag", "second-pair", "right-after-pair"],
)
def test_instance_root_refuses_a_late_flag(tmp_path, args):
    line = _assert_refused(tmp_path, *args)
    assert "unknown argument: --instance-root" in line
    assert "'--instance-root'" in line


def test_instance_root_refusal_returns_to_the_caller(tmp_path):
    result, seen = _instance_root(tmp_path, "--instance-root", "")

    # The wrapper's lines after the call ran, so the function returned and did not exit.
    assert seen["status"] == "1"
    assert result.returncode == 0


def test_argument_refusal_words_the_empty_argument(tmp_path):
    result = _source_and_call(tmp_path, _ARGUMENT_REFUSAL_WRAPPER, "")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "unknown argument: '' — the argument is empty\n"


@pytest.mark.parametrize("argument", ["--bogus", "spare word", "-n", "50%s\\n"])
def test_argument_refusal_names_the_argument_as_typed(tmp_path, argument):
    result = _source_and_call(tmp_path, _ARGUMENT_REFUSAL_WRAPPER, argument)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"unknown argument: '{argument}'\n"

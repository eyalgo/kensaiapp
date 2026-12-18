"""Layer 5 tests for `instance_root_probe`: scratch launchers run for real under the probe."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from testing.instance_root_probe import ProbeFiles, takes_instance_root

_PIN_RUN_SH = Path(__file__).resolve().parents[2] / "pin_run.sh"

_LAUNCHER = """#!/usr/bin/env bash
set -euo pipefail
CORE_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/../.." && pwd)"
source "$CORE_DIR/tools/pin_run.sh"
{before_entry}
pin_enter "$CORE_DIR" "${{BASH_SOURCE[0]}}" "$@" || exit $?
{parse}
"""

_ENTERS_THE_PAIR = 'case "${1:-}" in --instance-root) cd "$2" ;; esac'
_REFUSES_THE_PAIR = 'case "${1:-}" in --*) echo "unknown flag: $1" >&2; exit 1 ;; esac'
_USES_THE_SHARED_ENTRY = 'source "$CORE_DIR/tools/kensai/domain/pin_arguments.sh"\npin_instance_root skill "$@" || exit 1'


def _scratch_launcher(tmp_path: Path, parse: str, before_entry: str = "") -> tuple[Path, Path]:
    """A scratch core holding the real `pin_run.sh` and one launcher: `(launcher, core)`."""
    core = tmp_path / "core"
    (core / "tools").mkdir(parents=True)
    shutil.copy2(_PIN_RUN_SH, core / "tools" / "pin_run.sh")
    parser = Path("kensai/domain/pin_arguments.sh")
    (core / "tools" / parser).parent.mkdir(parents=True)
    shutil.copy2(_PIN_RUN_SH.parent / parser, core / "tools" / parser)
    launcher = core / "launchers" / "skill" / "launcher.sh"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(_LAUNCHER.format(before_entry=before_entry, parse=parse))
    return launcher, core


def _probe(launcher: Path, core: Path, scratch: Path) -> bool:
    return takes_instance_root(launcher, core, scratch, run=subprocess.run, files=ProbeFiles())


def test_a_launcher_that_enters_a_leading_pair_takes_the_flag(tmp_path):
    launcher, core = _scratch_launcher(tmp_path, _ENTERS_THE_PAIR)

    assert _probe(launcher, core, tmp_path / "scratch") is True


def test_a_launcher_that_refuses_a_leading_pair_does_not_take_the_flag(tmp_path):
    launcher, core = _scratch_launcher(tmp_path, _REFUSES_THE_PAIR)

    assert _probe(launcher, core, tmp_path / "scratch") is False


def test_a_launcher_using_pin_instance_root_takes_the_flag(tmp_path):
    launcher, core = _scratch_launcher(tmp_path, _USES_THE_SHARED_ENTRY)

    assert _probe(launcher, core, tmp_path / "scratch") is True


def test_a_launch_that_leaves_no_record_is_an_assertion_error(tmp_path):
    launcher, core = _scratch_launcher(
        tmp_path, _ENTERS_THE_PAIR, before_entry='echo "stopped early" >&2; exit 1'
    )

    with pytest.raises(AssertionError) as raised:
        _probe(launcher, core, tmp_path / "scratch")

    assert str(launcher) in str(raised.value)
    assert "stopped early" in str(raised.value)


def _tree(root: Path, but: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and but not in path.parents
    }


def test_the_probe_leaves_the_real_launcher_untouched(tmp_path):
    launcher, core = _scratch_launcher(tmp_path, _ENTERS_THE_PAIR)
    scratch = tmp_path / "scratch"
    before = _tree(tmp_path, but=scratch)

    _probe(launcher, core, scratch)

    assert _tree(tmp_path, but=scratch) == before

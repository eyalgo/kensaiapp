"""Contract tests for `walk/launcher.sh`.

**Named for the identity, `test_walk.py`** (`kensaiapp_structure.md` § Owner-run launcher
folder).

**The engine is stubbed, never run for real, except where a test says otherwise.** A real `--start`
would open a station and launch a real `claude --bg` run. What the engine does with its argv is
`core/tools/test_chain_development.py`'s to pin; this suite pins the argv this launcher builds.

**No test invokes a real notifier.** `KENSAIAPP_NOTIFIER` is cleared on every call — to a spy when a
test asks for one, to nothing otherwise.
"""


from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_walk_shared_helpers_1 import (
    _SCRIPT,
    run,
)



# --- --stop: the owner's brake, handed to the engine's --stop (CP-373) -------------------------


def test_stop_reaches_the_engine_stop_with_the_state_path(run):
    run.project("example-product")

    result = run("example-product", "--stop")

    assert result.returncode == 0, result.stderr
    assert run.engine_argv() == ["--stop", f"{run.root}/system/logs/chain-walk-example-product-state.json",
                                 "--steps", "walk"]


def test_stop_passes_the_notifier_it_resolved(run, tmp_path):
    run.project("example-product")
    run.env["KENSAIAPP_NOTIFIER"] = str(tmp_path / "notify.sh")

    run("example-product", "--stop")

    argv = run.engine_argv()
    assert argv[argv.index("--notifier") + 1] == str(tmp_path / "notify.sh")


def test_stop_prints_the_engines_line_and_exits_with_its_status(run):
    run.project("example-product")
    run.env["ENGINE_STUB_LINE"] = "stopped: nothing was live"
    run.env["ENGINE_STUB_EXIT"] = "3"

    result = run("example-product", "--stop")

    assert result.returncode == 3
    assert "stopped: nothing was live" in result.stdout


@pytest.mark.parametrize(
    "flag",
    [
        ("--dry-run",),
        ("--keep-awake",),
        ("--provider", "claude"),
        ("--context-cap", "1000"),
    ],
    ids=[
        "--dry-run",
        "--keep-awake",
        "--provider claude",
        "--context-cap 1000",
    ],
)
def test_stop_with_another_flag_dies_and_runs_no_engine(run, flag):
    run.project("example-product")

    after = run("example-product", "--stop", *flag)
    before = run("example-product", *flag, "--stop")

    for result in (after, before):
        assert result.returncode == 1
        assert "<project> --stop" in result.stderr
    assert run.engine_argv() == []


def test_the_usage_names_the_stop():
    header = _SCRIPT.read_text().split("set -euo pipefail", 1)[0]

    assert "<project> --stop" in header.split("# USAGE", 1)[1]


# CP-425: the usage message, the header's first USAGE line and the missing-value refusal name
# `hf`, in change_text.md's words.
_HF_USAGE = (
    "walk: usage: <CORE>/launchers/walk/launcher.sh <project>"
    " [--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake]"
    " [--context-cap <tokens>] [--gate-owners-mac] | <project> --stop"
)
_HF_HEADER_USAGE = (
    "<CORE>/launchers/walk/launcher.sh"
    " <project> [--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake]"
)


def test_the_usage_line_names_hf(run):
    result = run()

    assert result.returncode != 0
    assert _HF_USAGE in result.stderr
    assert run.engine_argv() == []


def test_the_header_usage_names_hf():
    header = {line.lstrip("#").strip() for line in _SCRIPT.read_text().splitlines()
              if line.startswith("#")}

    assert _HF_HEADER_USAGE in header


def test_a_provider_flag_with_no_value_is_refused_naming_the_five(run):
    run.project("example-product")

    result = run("example-product", "--provider")

    assert result.returncode != 0
    assert "walk: --provider needs claude, codex, gemini, hf or ollama" in result.stderr
    assert run.engine_argv() == []

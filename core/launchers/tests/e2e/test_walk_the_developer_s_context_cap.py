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



# --- the developer's context cap ------------------------------------------------------------------


def test_context_cap_is_passed_to_the_engine(run):
    run.project("example-product")

    result = run("example-product", "--context-cap", "80000")

    assert result.returncode == 0, result.stderr
    assert run.value("--context-cap") == "80000"


def test_context_cap_may_sit_beside_the_other_flags_in_either_order(run):
    run.project("example-product")

    run("example-product", "--keep-awake", "--context-cap", "80000")

    argv = run.engine_argv()
    assert argv[argv.index("--context-cap") + 1] == "80000"
    assert "--keep-awake" in argv


def test_no_context_cap_passes_none(run):
    """The engine's own default applies: nothing here restates it, so it cannot drift from it."""
    run.project("example-product")

    run("example-product")

    assert "--context-cap" not in run.engine_argv()


@pytest.mark.parametrize("cli", [
    ("--context-cap", "abc"),
    ("--context-cap", "0"),
    ("--context-cap", "-5"),
    ("--context-cap", "1.5"),
    ("--context-cap", ""),
    ("--context-cap",),
    ("--context-cap", "--keep-awake"),
])
def test_a_bad_context_cap_is_refused_before_the_engine(run, cli):
    run.project("example-product")

    for extra in ((), ("--dry-run",)):
        result = run("example-product", *cli, *extra)

        assert result.returncode != 0
        assert "--context-cap" in result.stderr and "positive integer" in result.stderr
        assert run.engine_argv() == [] and run.describe_argv() == []


def test_the_dry_run_prints_the_context_cap_it_would_pass(run):
    run.project("example-product")

    result = run("example-product", "--context-cap", "80000", "--dry-run")

    assert result.returncode == 0, result.stderr
    command = shlex.split(next(line for line in result.stdout.splitlines()
                               if "locked_python.sh " in line))
    assert command[command.index("--context-cap") + 1] == "80000"
    assert run.engine_argv() == []


def test_the_header_and_usage_name_the_context_cap_as_the_developers_alone():
    header = _SCRIPT.read_text().split("set -euo pipefail", 1)[0]
    usage = header.split("# USAGE", 1)[1]

    synopsis = usage.split("(run from", 1)[0]
    assert "--context-cap" in header.split("# USAGE", 1)[0]
    assert "--context-cap <tokens>" in synopsis
    assert "developer's run only" in usage.split("--context-cap <tokens>", 2)[2]

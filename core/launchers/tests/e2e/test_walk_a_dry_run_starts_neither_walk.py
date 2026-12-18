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
    _DEFINITION_LINES,
    _SIBLING_OF,
    _after_product_path,
    run,
)



# --- a dry run starts neither walk ----------------------------------------------------------------


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
def test_definition_dry_run_starts_nothing(run, definition):
    run.project("example-product", definition=definition)

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES[definition]
    assert "walk: change=2026-09-15_stub" in result.stdout
    assert "DRY RUN — would run:" in result.stdout
    assert run.describe_argv()[0] == "--describe"
    assert run.definition_calls("product") == [] and run.definition_calls("finish-line") == []
    assert run.change_calls() == [] and run.pending() == []


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
def test_definition_dry_run_prints_todays_change_dry_run_after_its_line(run, definition):
    """CP-448: the CP-440 line, then what a dry run prints today for the walk. Today's lines
    are a `none` dry run's on the same project and options, compared line for line, so an extra or
    a missing line fails as surely as a changed one."""
    run.project("example-product")
    cli = ("--dry-run", "--keep-awake", "--context-cap", "1000")
    baseline = run("example-product", *cli)
    assert baseline.returncode == 0, baseline.stderr
    run.rewrite_card("example-product", "**Definition:** none", f"**Definition:** {definition}")

    result = run("example-product", *cli)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        _DEFINITION_LINES[definition] if line == _DEFINITION_LINES["none"] else line
        for line in baseline.stdout.splitlines()]
    assert run.definition_calls(_SIBLING_OF[definition]) == [] and run.pending() == []

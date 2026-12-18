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
    run,
)



# --- the dry run ------------------------------------------------------------------------------


def test_the_dry_run_asks_the_engine_before_it_prints_and_starts_nothing(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0
    assert run.describe_argv()[0] == "--describe"
    assert run.engine_argv() == []
    assert "DRY RUN — would run:" in result.stdout
    # `printf '  %q'` puts two spaces before every token, so the pair is read as tokens rather
    # than as a single-space join.
    printed = result.stdout.split("DRY RUN — would run:")[1].split()
    assert printed[printed.index("--steps") + 1] == "walk"


@pytest.mark.parametrize("card_path, resolved", [
    ("products/thing", "{root}/products/thing"),
    ("/somewhere/else", "/somewhere/else"),
    ("~/products/thing", "{root}/home/products/thing"),
])
def test_the_dry_run_describe_argv_carries_the_resolved_product_path(run, card_path, resolved):
    """Row C1: `--describe` reads the per-task commits where the start will, so it is given the
    product path the start's argv carries — and the rest of its argv is what it was."""
    run.project("example-product", product_path=card_path)
    expected = resolved.format(root=run.root)

    run("example-product")
    started = run.value("--product-path")
    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert started == expected
    assert run.describe_argv() == [
        "--describe", f"{run.root}/system/logs/chain-walk-example-product-state.json",
        "--instance-root", str(run.root), "--product-path", expected,
        "--project", "example-product", "--steps", "walk"]


def test_the_dry_run_names_the_change_and_the_entry_step(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert "walk: change=2026-09-15_stub" in result.stdout
    assert "walk: entry step=design" in result.stdout


def test_a_walk_with_no_change_yet_still_dry_runs_and_says_so(run):
    """The difference from the sibling. Before `tobiishi-open` there IS no key, so a dry run that
    demanded one would refuse every walk this launcher exists to start."""
    run.project("example-product")
    run.env["DESCRIBE_STDOUT"] = "key=\nentry=station\n"

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "walk: change=(none yet)" in result.stdout
    assert "walk: entry step=station" in result.stdout
    assert "DRY RUN — would run:" in result.stdout


def test_a_dry_run_naming_no_entry_step_is_not_an_answer(run):
    """An exit 0 that names no step means the engine did not answer, and a DRY RUN block after it
    would report a walk nothing checked."""
    run.project("example-product")
    run.env["DESCRIBE_STDOUT"] = "key=\n"

    result = run("example-product", "--dry-run")

    assert result.returncode != 0
    assert "DRY RUN" not in result.stdout


def test_a_refused_describe_fails_the_dry_run_with_the_engines_reason(run):
    run.project("example-product")
    run.env["DESCRIBE_REFUSE"] = "more than one active change under ..."

    result = run("example-product", "--dry-run")

    assert result.returncode != 0
    assert "more than one active change" in result.stderr
    assert "DRY RUN" not in result.stdout

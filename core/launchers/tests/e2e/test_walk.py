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
    _EXAMPLE,
    run,
)



# --- the engine invocation --------------------------------------------------------------------


def test_hands_the_walk_to_the_engine_start_with_its_own_state_file(run):
    run.project("example-product")

    result = run("example-product")

    assert result.returncode == 0
    argv = run.engine_argv()
    assert argv[0] == "--start"
    assert argv[1] == f"{run.root}/system/logs/chain-walk-example-product-state.json"


def test_the_state_file_is_neither_siblings(run):
    """One state file IS one walk. A walk that shared either sibling's file could not run
    beside it, and the whole point of a separate name is that it can."""
    run.project("example-product")

    run("example-product")

    assert run.engine_argv()[1] not in (
        f"{run.root}/system/logs/chain-change-example-product-state.json",
        f"{run.root}/system/logs/chain-example-product-state.json",
    )


def test_start_is_given_every_flag_the_engine_requires_with_resolved_values(run):
    run.project("example-product", product_path="products/thing")

    run("example-product")

    assert run.value("--instance-root") == str(run.root)
    assert run.value("--product-path") == f"{run.root}/products/thing"
    assert run.value("--project") == "example-product"
    assert run.value("--core-dir") == str(run.core_dir)
    assert run.value("--shim-dir") == f"{run.root}/system/logs"


def test_dry_run_prints_the_pin_line(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_the_engine_is_started_from_the_pin(run):
    run.project("example-product")

    run("example-product")

    assert run.value("--core-dir") == str(run.core_dir)


def test_the_engine_is_told_which_table_and_given_no_spine(run):
    """The one thing this launcher says that its sibling does not. It names a table the engine
    holds; it does not hand one in, which is why there is still no `--spine` here."""
    run.project("example-product")

    run("example-product")

    assert run.value("--steps") == "walk"
    assert "--spine" not in run.engine_argv()


def test_the_engine_defaults_to_the_shared_engine_under_core(run):
    """With the override gone the dry run asks the REAL engine, so the default path is proven by
    a call that answers, not by a string the launcher printed. A project with nothing open is the
    state a walk is built to start in."""
    run.project("example-product")
    # The dry run asks the real engine, which reads the instance's own provider file.
    (run.root / ".providers.toml").write_text(
        _EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    (run.root / "system" / "projects" / "example-product" / "journey" / "shukuba").mkdir(parents=True)
    (run.root / "system" / "projects" / "example-product" / "journey" / "tobiishi").mkdir(parents=True)
    run.env.pop("LAUNCH_WALK_SCRIPT")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "entry step=station" in result.stdout
    assert f"{run.core_dir}/tools/chain_development.py" in result.stdout
    assert not (run.root / "system" / "logs").exists()

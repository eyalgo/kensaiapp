"""The setup step's launcher: the card half, then the skeleton half, in that order.

Layer 5 throughout (`<CORE>/doctrine/engineering/languages/shell/testing.md` § The layers) — the real
script through its real entry point, with the outside world stubbed. Two things are stubbed and
nothing else: a fake `claude` on `PATH` that records the argv it was handed, in the shape
`core/launchers/tests/e2e/test_launch_eval_fix.py` uses one; and the skeleton launcher, reached through
`LAUNCH_PRODUCT_CARD_SKELETON`, which records its own argv and replays a scripted stdout so a test
can say what its dry run found.

No case pays for a model run.
"""


from __future__ import annotations
import os
import re
import shlex
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from kensaiapp_launchers_conftest import _plugin_skills
from path_test_support import path_without_caffeinate
from provenance_test_support import (
    assert_provenance_stamped,
    REFUSED_OWN_INTELLIGENCE,
    place_own_skill,
    place_refused_own_skill,
)
from test_skill_launcher_telemetry import install_telemetry_command

from test_product_card_task_5_the_skeleton_half_dry_runs import (
    _SOMETHING_TO_CREATE,
)
from test_product_card import (
    run,
)



# --- Task 3, coverage the plan's behaviours did not name ----------------------------------------


def test_keep_awake_wraps_the_card_half_and_never_detaches_a_hold(run):
    """`--keep-awake` was added beyond the plan, so it owes its own cases. The wrapper form is what
    keeps `core/tools/test_keep_awake_binding.py` from reaching this file: caffeinate holds exactly
    as long as its own child, so there is no `-w` on a pid and nothing to release."""
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE

    result = run("example-product", "--keep-awake", use_env=env)

    assert result.returncode == 0, result.stderr
    recorded = run.caffeinate_argv()
    assert recorded, "caffeinate must have wrapped the card half"
    assert "-w" not in recorded[0].split(), recorded
    assert "claude" in recorded[0]


def test_keep_awake_without_caffeinate_on_path_still_runs_the_card_half_and_says_so(run):
    """caffeinate is macOS-only. Where it is absent, `--keep-awake` must not stop the card half:
    the launcher runs it unwrapped and reports the skip."""
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE
    bin_dir = run.root / "bin"
    (bin_dir / "caffeinate").unlink()
    env["PATH"] = path_without_caffeinate(env, run.root / "path-without-caffeinate")

    result = run("example-product", "--keep-awake", use_env=env)

    assert result.returncode == 0, result.stderr
    assert "caffeinate not found" in result.stdout and "skipped" in result.stdout, result.stdout
    assert run.caffeinate_argv() == []
    assert run.claude_argv(), "the card half must still have run"


def test_without_keep_awake_no_hold_is_taken_at_all(run):
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE

    run("example-product", use_env=env)

    assert run.caffeinate_argv() == []


def test_keep_awake_is_reported_by_the_dry_run(run):
    run.project("example-product")

    result = run("example-product", "--keep-awake", "--dry-run")

    assert "caffeinate" in result.stdout


def test_dry_run_states_the_arm_it_would_run_under(run, tmp_path):
    """`a-launcher-tags-its-own-run` — a dry run that hides the instrument is a dry run that
    lies. With a runnable telemetry command and a published endpoint file present,
    `run_telemetry` prints the arm it derived (this launcher's own directory name) even though
    the card half is `claude -p`, not `--bg`, and nothing is actually spawned under --dry-run."""
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "kensai.arm=product-card" in result.stdout
    assert "--settings" in result.stdout, "a dry run that hides the settings hides what a backgrounded run needs"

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
    _NOTHING_TO_CREATE,
    _SOMETHING_TO_CREATE,
)
from test_product_card import (
    run,
)



# --- Task 6 — the report names both halves and what each did ------------------------------------


def test_a_successful_run_reports_both_halves(run):
    """One command, two steps. A caller who reads only this output must be able to say which half
    did what, without opening two logs."""
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE

    result = run("example-product", use_env=env)

    assert result.returncode == 0, result.stderr
    assert "Card half" in result.stdout
    assert "Skeleton half" in result.stdout
    assert "placed" in result.stdout


def test_the_already_framed_run_reports_the_skeleton_as_skipped(run):
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _NOTHING_TO_CREATE

    result = run("example-product", use_env=env)

    assert "Card half" in result.stdout
    assert "already carries its skeleton" in result.stdout


def test_a_run_stopped_at_the_card_half_names_the_skeleton_as_not_reached(run):
    run.project("example-product")
    env = dict(run.env)
    env["CLAUDE_STUB_EXIT"] = "3"

    result = run("example-product", use_env=env)

    assert result.returncode != 0
    assert "not reached" in result.stderr.lower()

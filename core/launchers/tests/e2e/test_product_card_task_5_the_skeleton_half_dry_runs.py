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

from test_product_card import (
    run,
)



# --- Task 5 — the skeleton half dry-runs first --------------------------------------------------

_NOTHING_TO_CREATE = "DRY RUN — would create:"
_SOMETHING_TO_CREATE = "DRY RUN — would create:\n  file: Cargo.toml"


def test_an_already_framed_product_is_reported_and_the_skeleton_runs_once(run):
    """The owner's rule is "run the skeleton only where there is none". product-skeleton already
    never overwrites and leaves a built frame whole, so what is owed is that somebody says so — and
    the only thing that tells the two apart is how many times that half was invoked."""
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _NOTHING_TO_CREATE

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert len(run.skeleton_argv()) == 1, run.skeleton_argv()
    assert "--dry-run" in run.skeleton_argv()[0]
    assert "already" in result.stdout


def test_an_unframed_product_gets_the_skeleton_placed(run):
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE

    result = run("example-product", use_env=env)

    assert result.returncode == 0, result.stderr
    recorded = run.skeleton_argv()
    assert len(recorded) == 2, recorded
    assert "--dry-run" in recorded[0]
    assert "--dry-run" not in recorded[1]


def test_the_skeleton_half_is_handed_the_project_name(run):
    run.project("example-product")
    env = dict(run.env)
    env["SKELETON_DRY_STDOUT"] = _SOMETHING_TO_CREATE

    run("example-product", use_env=env)

    recorded = run.skeleton_argv()
    # `all()` over an empty list is True — the assertion below says nothing until this one holds.
    assert recorded, "the skeleton half must have been invoked at all"
    assert all("example-product" in line for line in recorded), recorded

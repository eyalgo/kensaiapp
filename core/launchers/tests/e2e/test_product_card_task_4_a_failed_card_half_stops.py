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



# --- Task 4 — a failed card half stops the run before the skeleton ------------------------------


def test_a_failed_card_half_never_reaches_the_skeleton(run):
    """The defect the order exists to prevent: a skeleton placed after a failed card step is placed
    against the card as it stood before, and the run looks like it worked. The exit code alone would
    not catch it — the skeleton's own argv log is what does."""
    run.project("example-product")
    env = dict(run.env)
    env["CLAUDE_STUB_EXIT"] = "3"

    result = run("example-product", use_env=env)

    assert result.returncode != 0
    assert run.claude_argv(), "the card half must have been attempted"
    assert run.skeleton_argv() == [], "the skeleton half must not have been reached"


def test_a_failed_card_half_says_which_half_failed(run):
    run.project("example-product")
    env = dict(run.env)
    env["CLAUDE_STUB_EXIT"] = "3"

    result = run("example-product", use_env=env)

    assert "card" in result.stderr.lower()

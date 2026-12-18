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



# --- Task 2 — the card is resolved before anything is spent -------------------------------------


def test_a_card_with_no_product_path_is_refused_naming_the_card(run):
    run.project("example-product", card="# example-product\n\n**Languages:** pylang\n")

    result = run("example-product")

    assert result.returncode != 0
    assert "Product path" in result.stderr
    assert "system/projects/example-product/project.md" in result.stderr


def test_a_product_path_still_carrying_its_placeholder_is_refused(run):
    """`project-stamp` stamps `products/<product-dir>`. A card still carrying it has never been
    pointed at a product, and both halves resolve every file from that field."""
    run.project("example-product", product_path="products/<product-dir>")

    result = run("example-product")

    assert result.returncode != 0
    assert "placeholder" in result.stderr


@pytest.mark.parametrize(
    "card",
    [
        "# example-product\n\n**Languages:** pylang\n",
        None,
    ],
    ids=["no-product-path", "placeholder-product-path"],
)
def test_a_card_refusal_happens_before_any_model_run(run, card):
    """The card half costs a model run. A card that cannot drive it is worth finding before that is
    spent, which is only observable as the stub's argv log being empty."""
    if card is None:
        run.project("example-product", product_path="products/<product-dir>")
    else:
        run.project("example-product", card=card)

    result = run("example-product")

    assert result.returncode != 0
    assert run.claude_argv() == []
    assert run.skeleton_argv() == []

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




# --- Task 7 — the manifest enumerates it --------------------------------------------------------

_STRUCTURE_MAP = Path(__file__).resolve().parents[3] / "doctrine" / "setup" / "kensaiapp_structure.md"


def _section(heading: str) -> str:
    text = _STRUCTURE_MAP.read_text()
    start = text.index(heading)
    end = text.index("\n### ", start + 1)
    return text[start:end]


def test_the_manifest_names_this_launcher_and_its_suite():
    """A launcher absent from the manifest is invisible to anyone reading the tree for what exists,
    which is the only reason that section is kept."""
    section = _section("### Owner-run launcher folder")

    assert "core/launchers/product-card/launcher.sh" in section
    assert "core/launchers/tests/e2e/test_product_card.py" in section


def test_the_manifest_records_that_this_launcher_waits():
    """The one fact in the entry a later edit can silently invalidate. Every sibling backgrounds its
    run; this one does not, and the manifest is where a reader comparing them finds out why."""
    section = _section("### Owner-run launcher folder")
    entry = section[section.index("core/launchers/product-card/launcher.sh") :]
    entry = entry[: entry.index("\n- `")]

    assert "--bg" in entry
    assert "product-skeleton" in entry

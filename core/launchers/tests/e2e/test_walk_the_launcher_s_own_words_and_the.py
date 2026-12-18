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
    _CORE,
    _DEFINITION_LINES,
    _SCRIPT,
    _after_product_path,
    run,
)



# --- the launcher's own words and the template ----------------------------------------------------


def test_template_card_is_accepted_by_the_reader(run):
    template = (_CORE / "templates" / "project_template.md").read_text()
    card = template.replace("products/<product-dir>", "products/thing")
    # The template's Behave line is undecided on purpose, and an undecided line halts the run.
    # A stamped card carries the call made, so the test makes one.
    undecided = "**Behave:** behave | none — <reason>"
    assert undecided in card
    card = card.replace(undecided, "**Behave:** none — a test card")
    run.project("example-product", card=card)

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES["full"]


def test_header_states_the_definition_contract():
    text = _SCRIPT.read_text()
    header, body = text.split("set -euo pipefail", 1)

    for heading in ("WHAT RUNS BEFORE THE WALK", 'WHY THE RULE OVER STEPS="walk" CHANGED',
                    "A CARD WITHOUT THE LINE IS REFUSED", "THE PENDING-LAUNCH RECORD"):
        assert f"# {heading}" in header
    assert "whose card" in header
    assert "**Definition:** line reading full, prd-and-finish-line or none" in header
    assert ("<CORE>/launchers/walk/launcher.sh <project> --after-definition <token> "
            "--definition-ended <end>") in header
    assert 'STEPS="walk"' in body
    assert [line for line in header.splitlines() if "Definition" in line]
    assert [line for line in body.splitlines() if "Definition:" in line and "grep" in line]


def test_the_provider_usage_entry_survives_the_new_prose():
    lines = _SCRIPT.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if re.match(r"#\s+--provider\s", line))
    entry = [lines[start]]
    for line in lines[start + 1:]:
        if not re.match(r"#\s{10,}\S", line):
            break
        entry.append(line)
    flat = " ".join(" ".join(part.lstrip("#").split()) for part in entry)

    assert ".providers.toml" in flat and "is refused" in flat
    assert "The force reaches a definition walk's runs too." in flat


def test_walk_runs_no_python3(run, tmp_path):
    run.project("example-product")
    real = run("example-product", "--dry-run")
    path, marker = python3_that_only_fails(tmp_path)
    run.env["PATH"] = path

    stubbed = run("example-product", "--dry-run")
    started = run("example-product")

    assert (stubbed.returncode, stubbed.stdout) == (real.returncode, real.stdout)
    assert started.returncode == 0, started.stderr
    assert run.engine_argv() != []
    assert python3_calls_outside_uv(marker) == []

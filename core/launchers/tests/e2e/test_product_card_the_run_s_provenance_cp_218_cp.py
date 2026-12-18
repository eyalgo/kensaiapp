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
    _SCRIPT,
    run,
)



# --- the run's provenance (CP-218, CP-221, CP-227, CP-229, CP-230) -----------------------------


def test_the_run_telemetry_call_carries_the_four_provenance_keys():
    support.assert_run_telemetry_call_carries_provenance(_SCRIPT)


def _dry_run_with_endpoint(run, tmp_path):
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    run.project("example-product")
    result = run("example-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    return result


def test_stamp_is_provider_claude_source_default_with_no_model_or_effort_and_the_argv_carries_neither(  # noqa: E501 — the instruction's own case name
    run, tmp_path
):
    """product-card resolves and has no intelligence/ folder, as on this tree: the card half is
    handed no model and no effort, stamped `default` after the project pair, and still runs as
    `claude -p` in the foreground."""
    place_own_skill(tmp_path, "product-card")
    result = _dry_run_with_endpoint(run, tmp_path)

    assert "kensai.project=example-product" in result.stdout
    assert_provenance_stamped(
        result.stdout, provider="claude", source="default", after=("project",)
    )
    assert "--model" not in result.stdout and "--effort" not in result.stdout
    assert re.search(r"\s-p\s", result.stdout), result.stdout


def test_an_own_skill_with_an_intelligence_file_is_handed_and_stamped_the_same_pair(run, tmp_path):
    """The skill dir the launcher already resolves is the one whose intelligence file the run goes
    at, and the stamp records the same pair from the same answer (CP-218)."""
    place_own_skill(tmp_path, "product-card", "**Model:** claude-opus-5-5\n**Effort:** high\n")
    result = _dry_run_with_endpoint(run, tmp_path)

    assert_provenance_stamped(
        result.stdout,
        provider="claude",
        model="claude-opus-5-5",
        effort="high",
        source="intelligence",
    )
    assert re.search(r"--model\s+claude-opus-5-5\s", result.stdout), result.stdout
    assert re.search(r"--effort\s+high\s", result.stdout), result.stdout


def test_an_unresolvable_own_skill_is_default_and_the_launch_proceeds(run, tmp_path):
    """The fixture's skills root holds no product-card: not a refusal, the provider default."""
    result = _dry_run_with_endpoint(run, tmp_path)

    assert_provenance_stamped(result.stdout, provider="claude", source="default")
    assert "--model" not in result.stdout and "--effort" not in result.stdout


@pytest.mark.parametrize("kind", sorted(REFUSED_OWN_INTELLIGENCE))
def test_an_own_skill_whose_intelligence_the_resolver_refuses_stops_the_launch(
    run, tmp_path, kind
):
    """tl_instruction Task 6: the resolver's exit 4 (no file for the provider) or 2 (a malformed
    one) stops the launch with the reader's own words behind the launcher's prefix, as the skill
    launcher's refusal does — before anything is tagged or handed a model."""
    refusal = place_refused_own_skill(tmp_path, "product-card", kind)
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    run.project("example-product")
    result = run("example-product", "--dry-run")

    assert result.returncode == 1, result.stdout
    assert result.stderr.endswith(f"product-card: {refusal}"), result.stderr
    assert "Telemetry:" not in result.stdout
